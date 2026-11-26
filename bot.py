"""Slime Bot entry point. Run with: python bot.py."""

import asyncio
import logging
import os
import signal

import discord
from discord import app_commands

from slime.runtime import bot
from slime import (
    administration,
    captcha,
    general,
    lifecycle,
    logging_events,
    members,
    messages,
    moderation,
    notifications,
    responses,
    roles,
)
from slime.web_server import start_web_server

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("slimebot")

# 開発者ユーザーID（管理者権限がなくても管理者コマンドを実行可能）
DEVELOPER_IDS: frozenset[int] = frozenset({
    1138411850795601941,
    1512036528052768819,
    1406250921272414320,
})


def is_developer(user: discord.abc.User | discord.Member | None) -> bool:
    """指定ユーザーが開発者一覧に含まれるか判定する。"""
    return user is not None and user.id in DEVELOPER_IDS


def is_admin_or_developer(interaction: discord.Interaction) -> bool:
    """管理者（サーバー管理者権限保持者）または開発者であれば True を返す。"""
    user = interaction.user
    if is_developer(user):
        return True

    if interaction.guild is not None and isinstance(user, discord.Member):
        return bool(user.guild_permissions.administrator)

    return False


def admin_or_developer_only():
    """管理者または開発者のみスラッシュコマンド実行を許可するチェック。"""

    async def predicate(interaction: discord.Interaction) -> bool:
        if is_admin_or_developer(interaction):
            return True
        raise app_commands.CheckFailure(
            "このコマンドを実行できるのはサーバー管理者または開発者のみです。"
        )

    return app_commands.check(predicate)


def apply_admin_check_to_tree(command_names: set[str] | None = None) -> None:
    """指定したコマンド名（未指定時は管理者系コマンド）に権限チェックを付与する。"""
    default_admin_commands = {
        "setchannel",
        "setlog",
        "logtoggle",
        "test",
        "testchannel",
        "exportconfig",
        "importconfig",
        "setwelcome",
        "setleave",
        "sendembed",
        "sendmessage",
        "spamsetting",
        "addrole",
        "addresponse",
        "delresponse",
        "captcha_setup",
        "settwitter",
    }
    target_names = command_names if command_names is not None else default_admin_commands
    check_decorator = admin_or_developer_only()

    for cmd in bot.tree.get_commands():
        if isinstance(cmd, app_commands.Command) and cmd.name in target_names:
            check_decorator(cmd)


apply_admin_check_to_tree()

_previous_tree_error = bot.tree.on_error


@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError,
) -> None:
    if isinstance(error, app_commands.CheckFailure):
        message = f"❌ {str(error) or 'このコマンドを実行する権限がありません。'}"
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
        return

    if _previous_tree_error is not None:
        await _previous_tree_error(interaction, error)
        return

    logger.exception("スラッシュコマンド実行中にエラーが発生しました: %s", error)
    if not interaction.response.is_done():
        await interaction.response.send_message(
            "❌ コマンド実行中にエラーが発生しました。",
            ephemeral=True,
        )


def _install_signal_handlers(loop: asyncio.AbstractEventLoop) -> None:
    """RenderのSIGTERM等による停止時にログを出力する。"""
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(
                sig,
                lambda s=sig: logger.info("シグナル %s を受信しました。シャットダウンします。", s.name),
            )
        except (NotImplementedError, RuntimeError):
            pass


async def main() -> None:
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        logger.error("DISCORD_TOKEN が環境変数に設定されていません。")
        return

    loop = asyncio.get_running_loop()
    _install_signal_handlers(loop)

    await start_web_server()
    logger.info("Slime Bot を起動します...")

    try:
        async with bot:
            await bot.start(token)
    except asyncio.CancelledError:
        logger.info("Botタスクがキャンセルされました。")
    except Exception:
        logger.exception("Botの実行中に致命的なエラーが発生しました。")
        raise


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("キーボード割り込みにより停止しました。")