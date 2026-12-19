"""Independent automatic editing. No other business feature or Agent is imported."""

AGENT_ID = "shuying-auto-edit"
AGENT_VERSION = 154

# Version of the actual selected-media input used by the independent cut reviewer.
CUT_BOUNDARY_OBSERVATION_VERSION = 4

# Source observation, audible evidence and delivery must read the same stream.
AUDIO_STREAM_POLICY = "first-audio-stream-v1"
