"""
Custom hook: auto-inject Ocp-Apim-Subscription-Key from Virtual Key metadata.

Usage:
  1. Create key: POST /key/generate {"metadata": {"apim_key": "xxx"}}
  2. Use key:    Authorization: Bearer sk-xxx (no extra_headers needed)
"""
import logging

from litellm.integrations.custom_logger import CustomLogger
from litellm.proxy.proxy_server import DualCache, UserAPIKeyAuth
from litellm.types.utils import CallTypesLiteral

logger = logging.getLogger("litellm.proxy.hooks.apim_key_hook")


def _mask(key: str) -> str:
    """Show first 4 and last 4 chars, mask the rest."""
    if len(key) <= 8:
        return key[:2] + "****"
    return key[:4] + "****" + key[-4:]


class ApimKeyHook(CustomLogger):
    async def async_pre_call_hook(
        self,
        user_api_key_dict: UserAPIKeyAuth,
        cache: DualCache,
        data: dict,
        call_type: CallTypesLiteral,
    ):
        metadata = user_api_key_dict.metadata or {}
        apim_key = metadata.get("apim_key")
        key_alias = getattr(user_api_key_dict, "key_alias", None) or "unknown"

        if apim_key:
            if "extra_headers" not in data:
                data["extra_headers"] = {}
            data["extra_headers"]["Ocp-Apim-Subscription-Key"] = apim_key
            print(
                f"ApimKeyHook: [{key_alias}] using METADATA apim_key: {_mask(apim_key)}",
                flush=True,
            )
        else:
            existing = (data.get("extra_headers") or {}).get(
                "Ocp-Apim-Subscription-Key"
            )
            if existing:
                print(
                    f"ApimKeyHook: [{key_alias}] using MODEL CONFIG default apim_key: {_mask(existing)}",
                    flush=True,
                )
            else:
                print(
                    f"ApimKeyHook: [{key_alias}] no apim_key found (metadata or config)",
                    flush=True,
                )

        return data


proxy_handler_instance = ApimKeyHook()
