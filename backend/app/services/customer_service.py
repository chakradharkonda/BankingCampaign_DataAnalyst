"""Customer data management service backed by bank-additional-full.csv + JSON store."""

import json
from typing import Any, Dict, List, Optional
import pandas as pd

from app.config import CUSTOMERS_STORE_PATH, DATASET_PATH


class CustomerService:
    """Manages campaign customer records without mutating the original CSV dataset."""

    def __init__(self) -> None:
        self._df: Optional[pd.DataFrame] = None
        self._custom_added: List[Dict[str, Any]] = []
        self._deleted_ids: set[str] = set()
        self._next_custom_seq: int = 1
        self._loaded: bool = False

    def load_data(self) -> None:
        """Load dataset and persisted custom additions/deletions once."""
        if self._loaded:
            return

        if not DATASET_PATH.exists():
            raise FileNotFoundError(f"Dataset not found at: {DATASET_PATH}")

        df = pd.read_csv(DATASET_PATH, sep=";")
        df = df.copy()
        df.insert(0, "customer_id", [f"CUST-{i:05d}" for i in range(1, len(df) + 1)])
        df["source"] = "dataset"
        self._df = df

        if CUSTOMERS_STORE_PATH.exists():
            with open(CUSTOMERS_STORE_PATH, "r", encoding="utf-8") as f:
                store = json.load(f)
            self._custom_added = store.get("added", [])
            self._deleted_ids = set(store.get("deleted_ids", []))
            self._next_custom_seq = int(store.get("next_custom_seq", len(self._custom_added) + 1))

        self._loaded = True

    def _persist_store(self) -> None:
        """Save custom additions and deletions to JSON."""
        CUSTOMERS_STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "added": self._custom_added,
            "deleted_ids": sorted(self._deleted_ids),
            "next_custom_seq": self._next_custom_seq,
        }
        with open(CUSTOMERS_STORE_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)

    def get_base_dataframe(self) -> pd.DataFrame:
        """Return the loaded base dataset DataFrame (read-only copy)."""
        self.load_data()
        assert self._df is not None
        return self._df

    def get_active_custom_customers(self) -> List[Dict[str, Any]]:
        """Return custom-added customers that have not been deleted."""
        self.load_data()
        return [c for c in self._custom_added if c["customer_id"] not in self._deleted_ids]

    def list_customers(
        self,
        limit: int = 50,
        offset: int = 0,
        job: Optional[str] = None,
        search: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Retrieve paginated customer records (custom additions first, then dataset)."""
        self.load_data()
        assert self._df is not None

        custom_records = self.get_active_custom_customers()
        df = self._df
        if self._deleted_ids:
            df = df[~df["customer_id"].isin(self._deleted_ids)]

        if job:
            job_lower = job.strip().lower()
            custom_records = [c for c in custom_records if str(c.get("job", "")).lower() == job_lower]
            df = df[df["job"].str.lower() == job_lower]

        if search:
            q = search.strip().lower()
            custom_records = [
                c for c in custom_records
                if q in str(c.get("customer_id", "")).lower()
                or q in str(c.get("job", "")).lower()
                or q in str(c.get("education", "")).lower()
            ]
            mask = (
                df["customer_id"].str.lower().str.contains(q, na=False)
                | df["job"].str.lower().str.contains(q, na=False)
                | df["education"].str.lower().str.contains(q, na=False)
            )
            df = df[mask]

        total = len(custom_records) + len(df)

        # Slice across custom_records + df cleanly
        results: List[Dict[str, Any]] = []
        if offset < len(custom_records):
            custom_slice = custom_records[offset : offset + limit]
            results.extend(custom_slice)
            remaining = limit - len(results)
            if remaining > 0:
                df_slice = df.iloc[0:remaining].drop(columns=["duration"], errors="ignore")
                results.extend(df_slice.to_dict(orient="records"))
        else:
            df_offset = offset - len(custom_records)
            df_slice = df.iloc[df_offset : df_offset + limit].drop(columns=["duration"], errors="ignore")
            results.extend(df_slice.to_dict(orient="records"))

        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "customers": results,
        }

    def get_customer(self, customer_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a single customer by customer_id."""
        self.load_data()
        assert self._df is not None

        if customer_id in self._deleted_ids:
            return None

        for c in self._custom_added:
            if c["customer_id"] == customer_id:
                return c

        match = self._df[self._df["customer_id"] == customer_id]
        if match.empty:
            return None

        record = match.iloc[0].drop(labels=["duration"], errors="ignore").to_dict()
        return record

    def add_customer(self, customer_data: Dict[str, Any]) -> Dict[str, Any]:
        """Add a new customer record and persist it."""
        self.load_data()

        assigned_id = customer_data.get("customer_id")
        if not assigned_id:
            assigned_id = f"NEW-{self._next_custom_seq:05d}"
            self._next_custom_seq += 1
        elif self.get_customer(assigned_id) is not None:
            raise ValueError(f"Customer with ID '{assigned_id}' already exists.")

        record = {**customer_data, "customer_id": assigned_id, "source": "custom"}
        # Remove from deleted_ids if re-adding a previously deleted ID
        self._deleted_ids.discard(assigned_id)
        self._custom_added.insert(0, record)
        self._persist_store()
        return record

    def delete_customer(self, customer_id: str) -> bool:
        """Delete a customer record by customer_id. Returns True if found and deleted."""
        self.load_data()
        assert self._df is not None

        if customer_id in self._deleted_ids:
            return False

        in_custom = any(c["customer_id"] == customer_id for c in self._custom_added)
        in_dataset = not self._df[self._df["customer_id"] == customer_id].empty

        if not in_custom and not in_dataset:
            return False

        if in_custom:
            self._custom_added = [c for c in self._custom_added if c["customer_id"] != customer_id]
        if in_dataset:
            self._deleted_ids.add(customer_id)

        self._persist_store()
        return True


customer_service = CustomerService()
