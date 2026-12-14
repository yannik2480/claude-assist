"""Constants for Claude Assist."""

DOMAIN = "claude_assist"

CONF_API_KEY = "api_key"
DEFAULT_HOST = "local-claude-assist"
DEFAULT_PORT = 8099

# The add-on allows up to 600 s per answer; give it a little more on our side.
REQUEST_TIMEOUT = 660

# Permission levels, from least to most access.
LEVEL_NONE = "none"
LEVEL_READ = "read"
LEVEL_CONTROL = "control"
LEVEL_EDIT = "edit"
LEVEL_ADMIN = "admin"
LEVELS = [LEVEL_NONE, LEVEL_READ, LEVEL_CONTROL, LEVEL_EDIT, LEVEL_ADMIN]

# Options
OPT_USER_LEVELS = "user_levels"  # {user_id: level}
OPT_NO_USER_LEVEL = "no_user_level"  # voice satellites, automations
OPT_EXPOSED_ONLY = "exposed_only"  # level "control": only entities exposed to Assist
OPT_DEVICE_LEVELS = "device_levels"  # {device_id: level} for voice satellites

# Device level meaning "use the level for requests without a user".
LEVEL_DEFAULT = "default"

DEFAULT_NO_USER_LEVEL = LEVEL_NONE
DEFAULT_EXPOSED_ONLY = True
