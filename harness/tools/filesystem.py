"""Ferramentas de sistema de arquivos: read, write, list, delete — todas limitadas ao workspace."""

from pathlib import Path

from harness.tools.registry import tool

# O diretório do workspace. Todas as ferramentas de sistema de arquivos operam dentro dele.
# Resolvemos uma vez na importação para um caminho absoluto canônico.
WORKSPACE = Path("./workspace").resolve()

# Cria o diretório do workspace se não existir. Idempotente.
WORKSPACE.mkdir(exist_ok=True)


def _resolve_path(path: str) -> Path:
    """
    Resolve `path` em relação ao workspace e confirma que permanece dentro dele.

    Levanta ValueError se o caminho resolvido escapar do WORKSPACE — esta é a
    restrição rígida que impede o agente de ler ou modificar qualquer coisa
    fora de seu sandbox.
    """
    # Passo 1: junta o caminho fornecido pelo usuário ao workspace e então canonicaliza.
    # A canonicalização expande segmentos `..` — sem ela, `../../../etc/passwd`
    # passaria pela verificação abaixo.
    target = (WORKSPACE / path).resolve()

    # Passo 2: confirma que o caminho canônico ainda está dentro do WORKSPACE.
    # Se `..` tirou o caminho do workspace, isso captura.
    if not target.is_relative_to(WORKSPACE):
        raise ValueError(f"path escapes workspace: {path}")

    return target


@tool
def read(path: str) -> str:
    """Lê o conteúdo de um arquivo do workspace, pelo caminho."""
    # Resolve com segurança, então lê o conteúdo de texto do arquivo em uma única chamada.
    return _resolve_path(path).read_text()


@tool
def write(path: str, content: str) -> str:
    """Escreve conteúdo em um arquivo do workspace, criando-o se necessário.
    Sobrescreve o arquivo se ele já existir. Retorna confirmação com contagem de bytes."""
    # Passo 1: resolve o caminho de destino com segurança.
    target = _resolve_path(path)

    # Passo 2: garante que os diretórios pais existam para que caminhos aninhados como
    # `notes/research/findings.md` funcionem sem uma chamada prévia de mkdir.
    target.parent.mkdir(parents=True, exist_ok=True)

    # Passo 3: escreve o conteúdo (sobrescreve se o arquivo existir).
    target.write_text(content)

    # Passo 4: retorna uma confirmação estruturada que o modelo pode verificar.
    return f"wrote {len(content)} bytes to {path}"


@tool
def list(path: str = ".") -> str:
    """Lista os arquivos e diretórios no caminho dado dentro do workspace.
    Por padrão, a raiz do workspace. Retorna uma entrada por linha."""
    # Passo 1: resolve o caminho com segurança. Por padrão, a raiz do workspace.
    target = _resolve_path(path)

    # Passo 2: recusa se o destino não for um diretório — retorna uma string de erro.
    if not target.is_dir():
        return f"error: not a directory: {path}"

    # Passo 3: ordena as entradas para saída determinística; anexa `/` a diretórios
    # para que o modelo possa distingui-los de arquivos de relance.
    entries = sorted(target.iterdir())
    return "\n".join(e.name + ("/" if e.is_dir() else "") for e in entries)


@tool
def mkdir(path: str) -> str:
    """Cria um diretório no workspace, incluindo quaisquer diretórios pais.
    Sem erro se o diretório já existir."""
    # Passo 1: resolve o caminho de destino com segurança.
    target = _resolve_path(path)

    # Passo 2: cria a árvore de diretórios. `parents=True` constrói a cadeia completa
    # para que o agente possa criar caminhos aninhados em uma única chamada. `exist_ok=True` torna
    # recriar um diretório existente uma operação nula em vez de um erro.
    target.mkdir(parents=True, exist_ok=True)

    return f"created directory {path}"


@tool
def delete(path: str) -> str:
    """Exclui um arquivo do workspace. Não exclui diretórios."""
    # Passo 1: resolve o caminho com segurança.
    target = _resolve_path(path)

    # Passo 2: recusa diretórios — exclusão recursiva tem raio de impacto muito alto
    # para o Capítulo 3 (o workspace está no host). A restrição afrouxa no Capítulo 5.
    if target.is_dir():
        return f"error: refusing to delete directory: {path}"

    # Passo 3: exclui o arquivo e confirma.
    target.unlink()
    return f"deleted {path}"