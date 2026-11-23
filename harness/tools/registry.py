"""Registro de ferramentas: armazena ferramentas, gera schemas, despacha chamadas."""

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from openai.types.chat import ChatCompletionFunctionToolParam
from openai.types.shared_params import FunctionDefinition
from pydantic import TypeAdapter


@dataclass
class Tool:
    """Uma ferramenta registrada — envolve uma função Python com seus metadados."""

    name: str
    description: str
    function: Callable
    schema: dict[str, Any]


class ToolRegistry:
    """Mantém ferramentas, expõe seus schemas, despacha chamadas recebidas."""

    def __init__(self) -> None:
        # Ferramentas indexadas por nome para busca de despacho em O(1).
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        # Última escrita vence se o mesmo nome for registrado duas vezes.
        self._tools[tool.name] = tool

    def get_schemas(self) -> list[ChatCompletionFunctionToolParam]:
        """Retorna a lista de schemas de ferramentas no formato tools= da OpenAI."""
        # Envolve o schema de cada ferramenta no envelope {"type": "function"} exigido pela OpenAI.
        return [
            ChatCompletionFunctionToolParam(
                type="function",
                function=FunctionDefinition(
                    name=t.name,
                    description=t.description,
                    parameters=t.schema,
                ),
            )
            for t in self._tools.values()
        ]

    def dispatch(self, name: str, arguments: dict[str, Any]) -> str:
        """Chama a ferramenta nomeada com os argumentos dados. Retorna sua saída em string."""
        # Rejeita nomes de ferramenta desconhecidos — retorna um erro que o modelo pode ler e do qual se recuperar.
        if name not in self._tools:
            return f"error: unknown tool '{name}'"

        # Executa a ferramenta, capturando qualquer exceção para que uma chamada com bug não quebre o loop.
        # O modelo vê a string de erro e decide o que fazer em seguida.
        # Capturar de forma ampla é intencional aqui: qualquer falha de ferramenta vira feedback.
        try:
            result = self._tools[name].function(**arguments)
            return str(result)
        except Exception as e:  # noqa: BLE001
            return f"error: {type(e).__name__}: {e}"


# O único registro global que o resto do harness importa.
registry = ToolRegistry()


def tool(func: Callable) -> Callable:
    """
    Decorador: registra uma função como ferramenta.

    Lê o nome, a docstring e os parâmetros tipados da função
    para construir o schema de ferramenta da OpenAI. Adiciona ao registro global.
    """
    # Passo 1: extrai metadados da própria função.
    name = func.__name__
    description = inspect.getdoc(func) or ""

    # Passo 2: constrói um schema JSON para os parâmetros da função via pydantic.
    # TypeAdapter introspecta a assinatura e produz um schema compatível com OpenAI.
    # `cast(Any, ...)` porque o pydantic aceita callables em tempo de execução, mas sua
    # assinatura é tipada como `type[T]`, que o pyright rejeita para funções.
    schema = TypeAdapter(cast(Any, func)).json_schema()

    # Passo 3: registra a ferramenta no registro global.
    registry.register(
        Tool(
            name=name,
            description=description,
            function=func,
            schema=schema,
        )
    )

    # Passo 4: retorna a função inalterada para que ainda possa ser chamada diretamente.
    return func