# Managed by Ansible (roles/litellm) — do not edit on the host.
#
# Pre-call hook that strips non-OpenAI metadata keys from chat messages.
#
# Why: Hermes's gateway leaks internal per-message metadata (timestamp,
# message_id, observed, finish_reason) into the request payload when it
# replays a stored session (upstream bugs NousResearch/hermes-agent#48523,
# #48386 — open as of 2026-07). Permissive providers ignore unknown keys;
# api.mistral.ai strictly validates and rejects the whole request with
# HTTP 422 "extra_forbidden: Extra inputs are not permitted". Scrubbing here
# protects every client of this proxy without patching each one.

from litellm.integrations.custom_logger import CustomLogger

# Keys the OpenAI chat schema actually accepts on a message object.
_ALLOWED_MESSAGE_KEYS = {
    "role",
    "content",
    "name",
    "tool_calls",
    "tool_call_id",
    "function_call",
}


class MessageMetadataScrubber(CustomLogger):
    async def async_pre_call_hook(
        self, user_api_key_dict, cache, data, call_type
    ):
        if call_type in ("completion", "acompletion", "text_completion"):
            messages = data.get("messages")
            if isinstance(messages, list):
                data["messages"] = [
                    {k: v for k, v in m.items() if k in _ALLOWED_MESSAGE_KEYS}
                    if isinstance(m, dict)
                    else m
                    for m in messages
                ]
        return data


proxy_handler_instance = MessageMetadataScrubber()
