"""Runtime configuration for the harness.

Each chapter of the course adds its constants here as you implement it
(step budget, tool timeouts, context thresholds, ...). MODEL is the one
constant every chapter depends on, so it reads the provider's model id
from the environment instead of hardcoding it.

Note: the reference implementation in ``harness-course-build`` ships a
fuller version of this file. When you copy it over, keep MODEL pointed
at your provider's model id -- ``openai/gpt-oss-120b`` for Groq -- or
leave it reading ``get_model()`` so ``LLM_MODEL`` in .env keeps working.
"""

from harness.llm import get_model

MODEL: str = get_model()
