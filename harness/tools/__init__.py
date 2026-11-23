"""Pacote de ferramentas: reexporta o registro e carrega os módulos de ferramentas por seus efeitos colaterais."""

# Importa cada módulo de ferramenta por seus efeitos colaterais (os decoradores @tool rodam na importação).
# Adicionando uma nova categoria de ferramenta? Adicione sua importação aqui.
import harness.tools.bash
import harness.tools.filesystem  # noqa: F401 — imported for side effects
import harness.tools.git  # noqa: F401 — imported for side effects

# Reexporta o registro para uso conveniente como `from harness.tools import registry`.
from harness.tools.registry import registry as registry