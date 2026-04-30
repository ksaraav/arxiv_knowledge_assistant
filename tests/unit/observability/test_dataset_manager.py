# ============================================
# Tests — Dataset Manager
# ============================================
"""Unit tests for src/observability/dataset_manager.py."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.observability.dataset_manager import (
    _dataset_name,
    add_items,
    create_dataset,
    delete_dataset,
    get_dataset,
    list_datasets,
    verify_paper_ingested,
)


class TestDatasetName:
    """Tests for _dataset_name helper."""

    def test_basic(self) -> None:
        assert _dataset_name("1706.03762") == "eval-1706.03762"

    def test_prefix(self) -> None:
        assert _dataset_name("2401.00001").startswith("eval-")


class TestCreateDataset:
    """Tests for create_dataset."""

    @patch("src.observability.dataset_manager.get_langfuse_client")
    @patch("src.observability.dataset_manager.verify_paper_ingested", new_callable=AsyncMock)
    @pytest.mark.asyncio
    async def test_creates_dataset(self, mock_verify: AsyncMock, mock_client_fn: MagicMock) -> None:
        mock_client = MagicMock()
        mock_client.api.datasets.get.side_effect = Exception("Not found")
        mock_client.create_dataset.return_value = MagicMock(
            id="ds-123", name="eval-1706.03762"
        )
        mock_client_fn.return_value = mock_client

        result = await create_dataset("1706.03762", description="Test dataset")

        mock_verify.assert_awaited_once_with("1706.03762")
        mock_client.create_dataset.assert_called_once()
        assert result["arxiv_id"] == "1706.03762"
        assert result["id"] == "ds-123"

    @patch("src.observability.dataset_manager.verify_paper_ingested", new_callable=AsyncMock)
    @pytest.mark.asyncio
    async def test_rejects_non_ingested_paper(self, mock_verify: AsyncMock) -> None:
        mock_verify.side_effect = ValueError("Paper 9999.99999 not found")

        with pytest.raises(ValueError, match="not found"):
            await create_dataset("9999.99999")

    @patch("src.observability.dataset_manager.get_langfuse_client")
    @patch("src.observability.dataset_manager.verify_paper_ingested", new_callable=AsyncMock)
    @pytest.mark.asyncio
    async def test_rejects_duplicate_dataset(self, mock_verify: AsyncMock, mock_client_fn: MagicMock) -> None:
        mock_client = MagicMock()
        mock_client.get_dataset.return_value = MagicMock(id="ds-existing")
        mock_client_fn.return_value = mock_client

        with pytest.raises(ValueError, match="already exists"):
            await create_dataset("1706.03762")


class TestAddItems:
    """Tests for add_items."""

    @patch("src.observability.dataset_manager.get_langfuse_client")
    def test_adds_items(self, mock_client_fn: MagicMock) -> None:
        mock_client = MagicMock()
        mock_client.create_dataset_item.return_value = MagicMock(id="item-1")
        mock_client_fn.return_value = mock_client

        items = [{"question": "What is attention?", "expected_answer": "A mechanism..."}]
        result = add_items("1706.03762", items)

        assert len(result) == 1
        assert result[0]["id"] == "item-1"

    def test_empty_items_raises(self) -> None:
        with pytest.raises(ValueError, match="empty"):
            add_items("1706.03762", [])

    @patch("src.observability.dataset_manager.get_langfuse_client")
    def test_missing_fields_raises(self, mock_client_fn: MagicMock) -> None:
        mock_client_fn.return_value = MagicMock()
        with pytest.raises(ValueError, match="missing required"):
            add_items("1706.03762", [{"question": "Q only"}])


class TestGetDataset:
    """Tests for get_dataset."""

    @patch("src.observability.dataset_manager.get_langfuse_client")
    def test_gets_dataset(self, mock_client_fn: MagicMock) -> None:
        mock_item = MagicMock(
            id="item-1",
            input={"question": "Q1"},
            expected_output={"answer": "A1"},
            metadata={},
        )
        mock_dataset = MagicMock(name="eval-1706.03762", id="ds-1", items=[mock_item])
        mock_client = MagicMock()
        mock_client.get_dataset.return_value = mock_dataset
        mock_client_fn.return_value = mock_client

        result = get_dataset("1706.03762")

        assert result["item_count"] == 1
        assert result["items"][0]["question"] == "Q1"


class TestListDatasets:
    """Tests for list_datasets."""

    @patch("src.observability.dataset_manager.get_langfuse_client")
    def test_filters_eval_datasets(self, mock_client_fn: MagicMock) -> None:
        ds1 = MagicMock(id="ds-1")
        ds1.name = "eval-1706.03762"
        ds2 = MagicMock(id="ds-2")
        ds2.name = "other-dataset"
        mock_client = MagicMock()
        mock_client.api.datasets.list.return_value = MagicMock(
            data=[ds1, ds2],
            meta=MagicMock(total_pages=1),
        )
        mock_client_fn.return_value = mock_client

        result = list_datasets()

        assert len(result) == 1
        assert result[0]["arxiv_id"] == "1706.03762"


class TestDeleteDataset:
    """Tests for delete_dataset."""

    @patch("src.observability.dataset_manager.get_settings")
    @patch("src.observability.dataset_manager.get_langfuse_client")
    def test_deletes(self, mock_client_fn: MagicMock, mock_settings_fn: MagicMock) -> None:
        mock_client = MagicMock()
        mock_client.api.datasets.get.return_value = MagicMock(id="ds-123")
        mock_client_fn.return_value = mock_client

        mock_settings = MagicMock()
        mock_settings.langfuse.host = "http://localhost:3000"
        mock_settings.langfuse.public_key = "pk-test"
        mock_settings.langfuse.secret_key = "sk-test"
        mock_settings_fn.return_value = mock_settings

        with patch("src.observability.dataset_manager.httpx") as mock_httpx:
            mock_httpx.delete.return_value = MagicMock(status_code=204)
            result = delete_dataset("1706.03762")

        assert result is True
        mock_httpx.delete.assert_called_once()
