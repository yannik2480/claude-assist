"""Constants for Claude Assist."""

DOMAIN = "claude_assist"

CONF_API_KEY = "api_key"
DEFAULT_HOST = "local-claude-assist"
DEFAULT_PORT = 8099

# The add-on allows up to 600 s per answer; give it a little more on our side.
REQUEST_TIMEOUT = 660
