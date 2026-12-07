"""Ferramenta bash: a meta-ferramenta que dá ao agente acesso ao shell."""

import os
import re
import shlex
import subprocess

from harness.tools.filesystem import WORKSPACE
from harness.tools.registry import tool

# Timeout por comando. Mais longo que os 10s do git porque o bash cobre trabalho real
# (instalações, chamadas de rede, execução de scripts) que legitimamente
# leva 30-60 segundos.
BASH_TIMEOUT = 60

# Lista de permissões: se não estiver vazia, apenas estes comandos podem rodar
# (verificados na posição de comando de cada token). Vazia = permissivo:
# qualquer comando fora da lista de bloqueio é permitido.
ALLOW_LIST: set[str] = {"pip", "python", "python3", "ls", "cat"}

# Lista de bloqueio: comandos que nunca podem rodar, verificados na posição de
# comando de cada token — inclusive após pipes, `&&`, quebras de linha e
# wrappers como `sudo`/`env`. Vazia = sem bloqueios.
#
# Precedência: a DENY_LIST vence em caso de conflito. Se um comando estiver nas
# duas listas, ele é rejeitado. Esse comportamento "fail closed" segue os
# padrões de políticas de segurança de produção (AWS IAM, firewalls, SELinux, etc.).
DENY_LIST: set[str] = {"pip"}

# Operadores que terminam um comando e iniciam outro. Inclui quebra de linha,
# `&` (background), agrupamento com parênteses e backticks, que antes passavam
# batido porque só `&&`, `||`, `;` e `|` eram considerados.
_COMMAND_BOUNDARIES = {"&&", "||", ";", "|", "&", "(", ")"}

# Operadores de redirecionamento (o shell os separa do restante dos tokens).
_REDIRECTION_OPS = {">", "<", ">>", "<<", "<<<", ">&", "<&", "<>", ">|"}

# Palavras que apenas envolvem/preparam o comando seguinte, sem executá-lo
# diretamente: palavras-chave de shell e invólucros de multi-ferramenta.
_KEYWORD_WRAPPERS = {
    "if",
    "then",
    "elif",
    "else",
    "while",
    "until",
    "do",
    "!",
    "{",
    "}",
    "busybox",
    "toybox",
}

# Prefixos que executam outro comando. `sudo -u root rm ...` e `env rm ...`
# seriam ignorados se apenas o primeiro token fosse verificado.
_WRAPPERS = {
    "sudo",
    "doas",
    "env",
    "command",
    "builtin",
    "exec",
    "nohup",
    "nice",
    "ionice",
    "time",
    "timeout",
    "stdbuf",
    "xargs",
} | _KEYWORD_WRAPPERS

# Opções, por wrapper, que consomem o token seguinte como valor. Sem isso,
# `sudo -u root rm ...` trataria `root` como comando e não chegaria no `rm`.
_ARG_OPTIONS: dict[str, set[str]] = {
    "sudo": {
        "-u",
        "--user",
        "-g",
        "--group",
        "-p",
        "--prompt",
        "-C",
        "--close-from",
        "-h",
        "--host",
        "-r",
        "--role",
        "-t",
        "--type",
        "-U",
        "--other-user",
        "-T",
        "--command-timeout",
        "-R",
        "--chroot",
        "-D",
        "--chdir",
    },
    "doas": {"-u"},
    "env": {"-u", "--unset", "-C", "--chdir", "-S", "--split-string"},
    "nice": {"-n", "--adjustment"},
    "ionice": {"-c", "--class", "-n", "--classdata", "-p", "--pid", "-u", "--uid"},
    "timeout": {"-s", "--signal", "-k", "--kill-after"},
    "time": {"-f", "--format", "-o", "--output"},
    "stdbuf": {"-i", "-o", "-e"},
}

_SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "mksh"}

# Flags de `find` que executam o token seguinte como comando.
_FIND_EXEC_FLAGS = {"-exec", "-execdir", "-ok", "-okdir"}

# Atribuição de ambiente antes do comando (`FOO=1 rm ...`).
_ASSIGNMENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")

# Flag de shell que carrega um script no argumento seguinte (`sh -c`, `bash -lc`).
_SHELL_C_FLAG_RE = re.compile(r"-[A-Za-z]*c[A-Za-z]*")


def _tokenize(command: str) -> list[str] | None:
    """Divide o comando em tokens, respeitando aspas e operadores de shell.

    Retorna None quando o comando não pode ser analisado (por exemplo, com
    aspas não fechadas), para que a política falhe de forma fechada.
    """
    # Junta continuações de linha (`\` no fim da linha) antes de separar.
    command = command.replace("\\\n", " ")
    tokens: list[str] = []
    # Cada linha é um comando separado: `cd x` + nova linha + `rm y` deve
    # verificar o `rm` também.
    for line in command.splitlines():
        lexer = shlex.shlex(line, posix=True, punctuation_chars="();<>|&`")
        lexer.whitespace_split = True
        try:
            tokens.extend(lexer)
        except ValueError:
            return None
        # A quebra de linha separa comandos como um `;`.
        tokens.append(";")
    return tokens


def _unwrap(tokens: list[str], start: int) -> tuple[int, str | None]:
    """Pula um wrapper e suas opções.

    Retorna o índice do próximo token e, quando o wrapper embute um comando em
    string (como `env -S 'rm x'`), esse comando para ser verificado de forma
    recursiva.
    """
    name = os.path.basename(tokens[start])
    i = start + 1
    n = len(tokens)

    if name in _KEYWORD_WRAPPERS:
        return i, None

    argful = _ARG_OPTIONS.get(name, set())
    while i < n and tokens[i].startswith("-") and tokens[i] != "-":
        option = tokens[i]
        if option == "--":
            i += 1
            break
        if name == "command" and option in {"-v", "-V"}:
            # `command -v`/`-V` apenas consultam um nome; não executam nada.
            return n, None
        i += 1
        if option in argful and i < n:
            value = tokens[i]
            if name == "env" and option in {"-S", "--split-string"}:
                return i + 1, value
            i += 1

    if name == "timeout" and i < n:
        # Após as flags vem a duração, não o comando.
        i += 1

    return i, None


def _shell_script(tokens: list[str], start: int) -> str | None:
    """Retorna o script passado a um shell via `-c`, se houver."""
    n = len(tokens)
    for i in range(start + 1, n):
        token = tokens[i]
        if token in _COMMAND_BOUNDARIES:
            break
        if _SHELL_C_FLAG_RE.fullmatch(token) and i + 1 < n:
            return tokens[i + 1]
    return None


def _skip_redirection(tokens: list[str], start: int) -> int:
    """Pula um redirecionamento e seu destino (inclusive descritor numérico)."""
    i = start
    n = len(tokens)
    if tokens[i].isdigit() and i + 1 < n and tokens[i + 1] in _REDIRECTION_OPS:
        i += 1
    i += 1  # operador
    if (
        i < n
        and tokens[i] not in _REDIRECTION_OPS
        and tokens[i] not in _COMMAND_BOUNDARIES
    ):
        i += 1  # destino
    return i


def _check_policy(command: str) -> str | None:
    """Verifica o comando em relação à lista de permissões e à lista de bloqueio.

    Retorna None se o comando for permitido, ou uma string de erro se não for.
    A lista de bloqueio vence em caso de conflito — um comando presente nas duas
    listas é rejeitado.

    A verificação é feita sobre a posição de comando de cada token, então
    caminhos (`/bin/rm`), atribuições (`FOO=1 rm`), wrappers (`sudo`, `env`,
    `timeout`), shells (`sh -c`), substituição (`$(...)`, backticks) e
    encadeamentos (incluindo quebra de linha e `&`) são considerados. Ainda é
    um guardrail de erros acidentais, não um sandbox de segurança.
    """
    tokens = _tokenize(command)
    if tokens is None:
        return "[policy] could not parse command — refusing to run."

    at_command = True
    in_backtick = False
    i = 0
    n = len(tokens)

    while i < n:
        token = tokens[i]

        # Backticks abrem e fecham uma substituição de comando.
        if token == "`":
            in_backtick = not in_backtick
            at_command = in_backtick
            i += 1
            continue

        if token in _COMMAND_BOUNDARIES:
            at_command = token != ")"
            i += 1
            continue

        if not at_command:
            if token in _FIND_EXEC_FLAGS:
                at_command = True
            elif token == "-delete" and "rm" in DENY_LIST:
                return (
                    "[policy] 'find -delete' is equivalent to 'rm', which is "
                    "on the deny-list — refusing to run."
                )
            i += 1
            continue

        # Redirecionamentos podem preceder o comando (`2>/dev/null rm ...`).
        if token in _REDIRECTION_OPS or (
            token.isdigit() and i + 1 < n and tokens[i + 1] in _REDIRECTION_OPS
        ):
            i = _skip_redirection(tokens, i)
            continue

        # `FOO=1 rm ...`: a atribuição não é o comando.
        if _ASSIGNMENT_RE.match(token):
            i += 1
            continue

        base = os.path.basename(token)

        if base in _WRAPPERS:
            i, script = _unwrap(tokens, i)
            if script is not None:
                error = _check_policy(script)
                if error:
                    return error
            continue

        # `eval "rm ..."` executa os argumentos como um novo comando.
        if base == "eval":
            script = " ".join(tokens[i + 1 :])
            if script:
                error = _check_policy(script)
                if error:
                    return error
            return None

        if base in DENY_LIST:
            return f"[policy] '{base}' is on the deny-list — refusing to run."

        if ALLOW_LIST and base not in ALLOW_LIST:
            return (
                f"[policy] '{base}' is not on the allow-list — "
                f"refusing to run. Allow-list currently permits: "
                f"{', '.join(sorted(ALLOW_LIST))}."
            )

        # `sh -c 'rm ...'`: verifica o script embutido.
        if base in _SHELLS:
            script = _shell_script(tokens, i)
            if script is not None:
                error = _check_policy(script)
                if error:
                    return error

        at_command = False
        i += 1

    return None


def _combine_output(stdout: str, stderr: str) -> str:
    """Combina stdout e stderr em uma única string para o modelo.

    stdout vem primeiro (geralmente a saída primária). stderr é anexado
    quando não vazio com um marcador para que o modelo possa distingui-los
    sem que estruturemos o retorno como um dict.
    """
    # Passo 1: normaliza o espaço em branco em ambos os fluxos.
    stdout = stdout.strip()
    stderr = stderr.strip()

    # Passo 2: retorna apenas o que não está vazio; adiciona um marcador entre eles
    # para que o modelo possa distinguir a saída padrão do fluxo de erro.
    if stdout and stderr:
        return f"{stdout}\n--- stderr ---\n{stderr}"
    return stdout or stderr


@tool
def bash(command: str) -> str:
    """Executa um comando bash no workspace e retorna sua saída combinada.

    O comando executa com o workspace como diretório de trabalho. A interpretação
    completa do shell é aplicada — pipes, redirecionamentos, expansão de variáveis
    e encadeamento de comandos funcionam como em um terminal real.

    Use bash para qualquer coisa que as ferramentas de sistema de arquivos ou git não cubram:
    executar scripts, invocar utilitários do sistema (grep, find, curl, wc, sort),
    instalar pacotes (pip install ...), ou executar código que o agente escreveu
    em um arquivo (python script.py, node script.js).

    Retorna stdout seguido de stderr (quando não vazio). Códigos de saída diferentes
    de 0 são expostos com um prefixo [bash exit N] para que o modelo possa
    reconhecer falhas e se recuperar.
    """

    # Verificação de política antes de tocar no subprocess. Rejeição rápida —
    # nenhum shell é invocado, sem efeitos colaterais, apenas a string de erro
    # retornada ao modelo para que ele possa montar um comando diferente.
    policy_error = _check_policy(command)
    if policy_error:
        return policy_error

    try:
        # Passo 1: executa o comando com o workspace como diretório de trabalho.
        result = subprocess.run(
            command,
            shell=True,
            cwd=WORKSPACE,
            capture_output=True,
            text=True,
            timeout=BASH_TIMEOUT,
            check=False,  # saídas não-zero são expostas como texto, não levantadas
        )
    except subprocess.TimeoutExpired:
        # Passo 2a: em timeout, diz ao modelo explicitamente o que aconteceu e
        # qual deve ser seu próximo movimento.
        return (
            f"[bash timeout after {BASH_TIMEOUT}s] Command was killed. "
            f"If this was expected to take longer, consider running it "
            f"in pieces or breaking the work up."
        )

    # Passo 2b: monta a saída que o modelo verá.
    output = _combine_output(result.stdout, result.stderr) or "(no output)"

    # Passo 3: antecede um marcador de falha em saída não-zero, para que o modelo
    # possa ver sucesso/falha de relance sem analisar códigos de saída.
    if result.returncode != 0:
        return f"[bash exit {result.returncode}] {output}"

    return output
