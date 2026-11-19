"""Tool package: re-exports the registry and loads tool modules for their side effects."""

# Import each tool module for its side effects (the @tool decorators run on import).
# Add a new tool category? Add its import here.
import harness.tools.bash
import harness.tools.filesystem  # noqa: F401 — imported for side effects
import harness.tools.git  # noqa: F401 — imported for side effects

# Re-export the registry for convenient `from harness.tools import registry`.
from harness.tools.registry import registry as registry
