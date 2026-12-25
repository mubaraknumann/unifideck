"""Sign-out RPCs: a thin proxy to ``services/store_sign_out.py``."""
from __future__ import annotations

from typing import Any

from unifideck.core.types.identifiers import (
    InvalidIdentifierError,
    validate_store_id,
)
from unifideck.rpc.errors import RpcError
from unifideck.services.store_sign_out import SignOutError, StoreSignOut

from ._storage_paths import _size_cache_file


class StoreSignOutRPCMixin:
    """Sign out of one store and remove its shortcuts and cached data."""

    registry: Any
    services: Any
    sync_service: Any
    cache: Any
    config: Any

    def _sign_out_service(self) -> StoreSignOut:
        if self.sync_service is None or getattr(self.services, "shortcut", None) is None:
            raise RpcError("service_unavailable", service="shortcut")
        return StoreSignOut(
            registry=self.registry, services=self.services,
            sync_service=self.sync_service, cache=self.cache,
            size_cache_path=_size_cache_file(self.config),
        )

    def _known_store(self, store: str) -> str:
        try:
            store = validate_store_id(store)
        except InvalidIdentifierError as e:
            raise RpcError("invalid_identifier", reason=str(e)) from e
        if self.registry.get_store(store) is None:
            raise RpcError("store_not_found", store=store)
        return store

    async def get_store_sign_out_info(self, store: str) -> dict[str, Any]:
        """What the sign-out dialog asks about.

        ``{installed_titles, prefix_always_deleted, unuploaded_saves}``.
        """
        return await self._sign_out_service().info(self._known_store(store))

    async def sign_out_store(
        self, store: str, uninstall_games: bool = False,
        delete_prefixes: bool = False,
    ) -> dict[str, Any]:
        """Sign out, and delete the store's shortcuts and cached data.

        Returns ``{removed_app_ids, uninstalled, failed}``. The ids are
        unsigned; the frontend removes them from the running Steam client.
        """
        try:
            outcome = await self._sign_out_service().sign_out(
                self._known_store(store), uninstall=uninstall_games,
                delete_prefixes=delete_prefixes,
            )
        except SignOutError as e:
            raise RpcError("sign_out_failed", store=store, reason=str(e)) from e
        return {
            "removed_app_ids": outcome.removed_app_ids,
            "uninstalled": outcome.uninstalled,
            "failed": outcome.failed,
        }

    async def clean_up_signed_out_stores(self) -> dict[str, Any]:
        """After a sync: delete what is left of the stores signed out of."""
        return {"removed_app_ids": await self._sign_out_service().clean_up()}
