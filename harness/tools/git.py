"""Ferramentas de git: envolvem operações de commit/diff/log/checkout/branch como ferramentas do harness.

Todas as operações executam com o workspace como diretório de trabalho — fixado por
código, não fornecido pelo modelo. O workspace é auto-inicializado como um repositório
git no momento da importação, para que o agente nunca precise lembrar de fazer `git init`.
"""

import subprocess

from harness.tools.filesystem import WORKSPACE
from harness.tools.registry import tool

# Timeout para cada invocação do git, em segundos. Operações git devem ser
# rápidas em um repositório local; se uma travar, encerre-a em vez de congelar o agente.
GIT_TIMEOUT = 10


def _run_git(*args: str) -> str:
    """
    Executa um comando git no workspace e retorna uma string de saída combinada.

    O diretório de trabalho do primeiro argumento é fixado em WORKSPACE — o
    modelo não pode influenciá-lo. Códigos de saída diferentes de zero não são
    levantados; a saída é retornada com uma nota de código de saída para que o
    modelo possa lê-la e decidir o que fazer.
    """
    # Passo 1: invoca o git na forma de lista de argumentos (sem shell, sem risco de injeção).
    # cwd=WORKSPACE é a restrição rígida de escopo da operação.
    result = subprocess.run(
        ["git", *args],
        cwd=WORKSPACE,
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT,
        check=False,  # Não levanta em saída não-zero; o modelo trata os erros.
    )

    # Passo 2: extrai o texto de saída do comando. Prefere stdout; recorre a
    # stderr apenas quando stdout está vazio, porque alguns comandos git (como `log`
    # em um repositório vazio) colocam informações úteis no stderr.
    output = result.stdout.strip() or result.stderr.strip()

    # Passo 3: se o git retornou não-zero, antecede uma nota de código de saída para que
    # o modelo possa reconhecer e se recuperar de erros sem analisar códigos de saída.
    if result.returncode != 0:
        return f"[git exit {result.returncode}] {output}"

    return output or "(no output)"


# Auto-inicializa o workspace como repositório git no momento da importação.
# Esta é uma restrição rígida que evita falhas do tipo "esqueci de inicializar".
if not (WORKSPACE / ".git").exists():
    _run_git("init")
    # Define um nome de branch padrão e uma identidade de base para que commits funcionem
    # de imediato, mesmo em sistemas sem configuração global de git.
    _run_git("config", "user.name", "agent")
    _run_git("config", "user.email", "agent@harness.local")
    _run_git("symbolic-ref", "HEAD", "refs/heads/main")


@tool
def git_status() -> str:
    """Mostra o status atual da árvore de trabalho — arquivos modificados, preparados e não rastreados."""
    return _run_git("status", "--short")


@tool
def git_diff(path: str = "") -> str:
    """Mostra alterações não preparadas no workspace. Opcionalmente restringe a um único caminho."""
    # Passo 1: monta a lista de argumentos. Caminho vazio = diff de tudo.
    args = ["diff"]
    if path:
        args.append(path)

    # Passo 2: executa o git diff.
    return _run_git(*args)


@tool
def git_log(limit: int = 10) -> str:
    """Mostra o histórico recente de commits. Por padrão, os últimos 10 commits."""
    # `--oneline` mantém a saída compacta; o modelo pode pedir mais detalhes
    # lendo commits específicos depois, se necessário.
    return _run_git("log", f"--max-count={limit}", "--oneline")


@tool
def git_commit(message: str) -> str:
    """Prepara todas as alterações atuais e as commita com a mensagem dada.
    Retorna o hash do commit em caso de sucesso, ou um erro em caso de falha (ex.: nada a commitar)."""
    # Passo 1: prepara todas as alterações atuais — equivalente a `git add -A`.
    _run_git("add", "-A")

    # Passo 2: commita. Saída não-zero aqui é comum (nada a commitar);
    # _run_git retorna a explicação ao modelo em vez de levantar exceção.
    return _run_git("commit", "-m", message)


@tool
def git_checkout(ref: str) -> str:
    """Alterna para um commit ou branch. Usado tanto para rollback (a um commit anterior)
    quanto para troca de branch (para uma branch irmã)."""
    # O agente normalmente chama git_log primeiro para encontrar um hash de commit para rollback,
    # ou git_branch para encontrar um nome de branch para a qual trocar.
    return _run_git("checkout", ref)


@tool
def git_branch(name: str = "") -> str:
    """Lista branches se chamada sem argumento. Cria uma nova branch se um nome for dado.
    NÃO troca para a nova branch — chame git_checkout depois para trocar."""
    # Passo 1: sem nome = lista branches (com um asterisco ao lado da atual).
    if not name:
        return _run_git("branch")

    # Passo 2: nome dado = cria uma nova branch no HEAD atual.
    # O agente deve chamar git_checkout(name) separadamente para de fato trocar.
    return _run_git("branch", name)