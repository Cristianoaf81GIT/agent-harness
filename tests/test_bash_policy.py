"""Testes da verificação de política da ferramenta bash.

Executar a partir da raiz do repositório:

    python -m unittest discover -s tests -v
"""

import unittest
from unittest.mock import patch

import harness.tools.bash as bash_module
from harness.tools.bash import _check_policy, bash

# Comandos que devem ser recusados com o DENY_LIST padrão
# (`rm`, `sudo`, `dd`, `mkfs`).
DENIED = [
    # Forma direta e variações de caminho/aspas.
    "rm -rf build",
    "rm",
    "/bin/rm build",
    "./rm build",
    "'rm' build",
    "\\rm build",
    # Encadeamentos que antes escapavam.
    "echo ok\nrm -rf build",
    "echo ok\r\nrm -rf build",
    "echo ok & rm -rf build",
    "cd /tmp && rm -rf build",
    "true || rm -rf build",
    "echo x | rm",
    "echo x; rm",
    # Shells com script embutido.
    "bash -c 'rm -rf build'",
    "sh -lc 'rm -rf build'",
    "/bin/bash -c 'rm -rf build'",
    # Wrappers.
    "env rm -rf build",
    "env -i FOO=1 rm -rf build",
    "env -S 'rm -rf build'",
    "command rm -rf build",
    "timeout 5 rm -rf build",
    "timeout -s KILL 5 rm -rf build",
    "nice -n 5 rm -rf build",
    "nice rm -rf build",
    "xargs rm",
    "xargs -0 rm",
    "sudo -u root rm -rf build",
    "doas -u root rm -rf build",
    "busybox rm -rf build",
    # Substituição, subshell e agrupamento.
    "echo $(rm -rf build)",
    "echo `rm -rf build`",
    "(rm -rf build)",
    "{ rm -rf build; }",
    # Atribuições e redirecionamentos.
    "FOO=1 rm -rf build",
    "FOO=1 BAR=2 rm -rf build",
    "2>/dev/null rm -rf build",
    ">/dev/null rm -rf build",
    # `find` executando/deletando.
    "find . -exec rm {} ;",
    "find . -delete",
    # `eval`.
    "eval 'rm -rf build'",
]

# Comandos comuns que precisam continuar permitidos.
ALLOWED = [
    "echo hi",
    "ls -la",
    "git status",
    "python script.py",
    "cat file | grep foo",
    "grep rm file",
    'echo "rm is bad"',
    "man rm",
    "which rm",
    "command -v rm",
    "echo $HOME",
    "bash script.sh",
    "find . -name '*.py'",
    "timeout 5 echo hi",
    "nice -n 5 echo hi",
    "xargs echo",
    "sudo -u root echo hi",
    "echo 'a; b'",
]


class DenyListTest(unittest.TestCase):
    def test_denied_commands_are_rejected(self) -> None:
        for command in DENIED:
            with self.subTest(command=command):
                self.assertIsNotNone(
                    _check_policy(command),
                    f"deveria ser recusado: {command!r}",
                )

    def test_allowed_commands_pass(self) -> None:
        for command in ALLOWED:
            with self.subTest(command=command):
                self.assertIsNone(
                    _check_policy(command),
                    f"deveria ser permitido: {command!r}",
                )

    def test_deny_list_wins_over_allow_list(self) -> None:
        with (
            patch.object(bash_module, "DENY_LIST", {"rm"}),
            patch.object(bash_module, "ALLOW_LIST", {"rm", "ls"}),
        ):
            self.assertIsNotNone(_check_policy("rm -rf build"))
            self.assertIsNone(_check_policy("ls"))

    def test_empty_lists_are_permissive(self) -> None:
        with (
            patch.object(bash_module, "DENY_LIST", set()),
            patch.object(bash_module, "ALLOW_LIST", set()),
        ):
            self.assertIsNone(_check_policy("rm -rf build"))

    def test_unparseable_command_fails_closed(self) -> None:
        self.assertIsNotNone(_check_policy("echo 'aspas sem fechar"))


class AllowListTest(unittest.TestCase):
    def test_only_allow_listed_commands_pass(self) -> None:
        with (
            patch.object(bash_module, "DENY_LIST", set()),
            patch.object(bash_module, "ALLOW_LIST", {"ls", "echo"}),
        ):
            self.assertIsNone(_check_policy("ls -la"))
            self.assertIsNone(_check_policy("echo hi"))
            self.assertIsNotNone(_check_policy("rm -rf build"))
            # Caminho absoluto é reduzido ao nome do comando.
            self.assertIsNone(_check_policy("/bin/ls"))
            # Wrappers não enganam a allow-list.
            self.assertIsNotNone(_check_policy("sudo -u root rm -rf build"))


class BashToolIntegrationTest(unittest.TestCase):
    def test_denied_command_never_reaches_subprocess(self) -> None:
        output = bash("rm --version")
        self.assertIn("deny-list", output)
        self.assertNotIn("GNU coreutils", output)


if __name__ == "__main__":
    unittest.main()
