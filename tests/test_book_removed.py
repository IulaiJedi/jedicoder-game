"""Книги в игре больше нет (выпуск 0.12.3).

2026-11-02 страницу Книги на сайте удалили: `/kniga/*` и `/game` уводят на
главную. А игра на входе в акт после первого ранга печатала ссылку на
Книгу, спрашивала «Открывать Книгу в браузере?» и по `book yes` открывала
браузер на мёртвую страницу. 2026-11-16 оператор решил: без приложения
Голокрон игру не предлагать нигде. Адрес игры для людей — страница
приложения.

Стражи держат обе половины. Экран входа о Книге молчит на любом ранге, в
приложении и вне его. Ручки `book` нет. Публичные тексты зовут в приложение
и не зовут играть в терминале без него. Поле сохранения `book_open` не
мигрирует: старое сохранение читается как раньше, его просто никто не
читает.
"""
import json
import subprocess
from pathlib import Path

import pytest

from jedicoder import cli, ranks
from jedicoder import state as st

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"
GOLOKRON_PAGE = "https://jedicoder.store/golokron"

#: Тексты, которые уезжают в публичный выпуск и читаются людьми до игры.
PUBLIC_TEXTS = ("README.md", "docs/how-to-play.md")


@pytest.fixture
def paths(tmp_path, content_root, quests_root):
    return {
        "state_path": tmp_path / "state.json",
        "content_root": content_root,
        "quests_root": quests_root,
    }


def run(argv, paths, capsys):
    code = cli.main(argv, **paths)
    return code, capsys.readouterr().out


def _seeker(book_open=None):
    """Тот, кто закрыл Акт 1; `book_open` — ответ из прежней версии игры."""
    data = st.default_state("local-test")
    ranks.enter_act(data, 1)
    ranks.close_act(data, 1)
    if book_open is not None:
        data["book_open"] = book_open
        data["book_asked"] = True
    return data


def _youngling():
    return st.default_state("local-test")


@pytest.fixture
def no_browser(monkeypatch):
    """Запуски программ с адресом на входе в акт — записаны, но не выполнены.

    Прежняя игра открывала браузер через `subprocess.Popen` с адресом
    последним аргументом. Такой запуск здесь записывается и не идёт дальше:
    вернись поломка — тест упадёт, а браузер на машине не откроется. Прочие
    запуски (git и проверки) идут как обычно.
    """
    launched = []
    real = subprocess.Popen

    def record(*args, **kwargs):
        command = args[0] if args else kwargs.get("args")
        if "http" in str(command):
            launched.append(command)
            raise OSError("адрес не открываем: {}".format(command))
        return real(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", record)
    return launched


@pytest.mark.parametrize("inside_golokron", [False, True],
                         ids=["terminal", "golokron"])
@pytest.mark.parametrize("save,act", [
    (_youngling, 1),
    (_seeker, 1),
    (_seeker, 2),
    (lambda: _seeker(book_open=True), 2),
], ids=["youngling-act1", "seeker-act1", "seeker-act2", "old-yes-act2"])
def test_enter_screen_never_mentions_the_book(
        paths, capsys, monkeypatch, no_browser, inside_golokron, save, act):
    if inside_golokron:
        monkeypatch.setenv(cli.GOLOKRON_MARK, "1")
    else:
        monkeypatch.delenv(cli.GOLOKRON_MARK, raising=False)
    st.save(save(), paths["state_path"])
    code, out = run(["enter", str(act)], paths, capsys)
    assert code == 0, out
    assert "Акт {}.".format(act) in out
    for word in ("Книг", "книг", "kniga", "браузер"):
        assert word not in out, word
    # Ответ «да» из прежней версии браузер больше не открывает.
    assert no_browser == []


def test_old_answer_about_the_book_stays_in_the_save(paths, capsys, no_browser):
    """Поле не мигрирует и не стирается: откатившийся на 0.12.2 его найдёт."""
    st.save(_seeker(book_open=True), paths["state_path"])
    assert run(["enter", "2"], paths, capsys)[0] == 0
    data = st.load(paths["state_path"])
    assert data["book_open"] is True
    assert data["book_asked"] is True


def test_book_is_an_unknown_command(paths, capsys):
    st.save(_seeker(book_open=False), paths["state_path"])
    assert "book" not in cli.SUBCOMMANDS
    assert "book" not in cli.HANDLERS
    for argv in (["book"], ["book", "yes"]):
        code, out = run(argv, paths, capsys)
        assert code == 1
        assert out.startswith("Неизвестная команда 'book'."), out
    # Отказ ничего не записал.
    assert st.load(paths["state_path"])["book_open"] is False


def test_the_engine_keeps_nothing_of_the_book():
    for name in ("BOOK_QUESTION", "BOOK_KEY_HINT", "BOOK_ANSWERS",
                 "_book_url", "_open_in_browser", "_cmd_book"):
        assert not hasattr(cli, name), name


def _plugin_texts():
    for path in sorted(PLUGIN.rglob("*")):
        if path.suffix in (".md", ".py", ".sh", ".json", ".ts", ".tsx"):
            yield path


def test_no_plugin_file_links_the_book_or_the_old_game_page():
    offenders = [
        str(path.relative_to(ROOT))
        for path in _plugin_texts()
        if "kniga" in path.read_text(encoding="utf-8")
        or "jedicoder.store/game" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_no_skill_or_command_asks_about_the_book():
    """Шаг «игра напечатала вопрос про Книгу» ушёл из скиллов всех актов."""
    texts = sorted(PLUGIN.glob("skills/*/SKILL.md")) + sorted(
        PLUGIN.glob("commands/*.md")
    )
    offenders = [
        str(path.relative_to(ROOT))
        for path in texts
        for word in ("Книг", "book yes", "book no", "`book`")
        if word in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_plugin_homepage_is_the_golokron_page():
    manifest = json.loads(
        (PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
    )
    assert manifest["homepage"] == GOLOKRON_PAGE


@pytest.mark.parametrize("relpath", PUBLIC_TEXTS)
def test_public_texts_send_people_to_the_app(relpath):
    text = (ROOT / relpath).read_text(encoding="utf-8")
    assert GOLOKRON_PAGE in text
    for stale in ("Как начать в терминале", "/game", "без приложения",
                  "kniga", "Книг"):
        assert stale not in text, stale
    # Ставить плагин руками из терминала никто не зовёт.
    assert "claude plugin install" not in text
    assert "--dangerously-skip-permissions" not in text


def test_readme_keeps_the_author_block():
    """Блок автора со ссылками — слово оператора: не убирать."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    block = text.split("## Автор и куда писать", 1)[1].split("\n## ", 1)[0]
    for link in ("https://t.me/vibecodejedi", "https://instagram.com/iulaijedi",
                 "https://t.me/Jedicoderstore_bot"):
        assert link in block, link
