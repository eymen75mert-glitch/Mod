# -*- coding: utf-8 -*-

import os
import re
import sqlite3
import asyncio
import discord
from discord.ext import commands

# ============================================================
# RAILWAY AYARLARI
# ============================================================

TOKEN = os.getenv("DISCORD_TOKEN")

try:
    LOG_CHANNEL_ID = int(os.getenv("LOG_CHANNEL_ID", "0"))
except ValueError:
    LOG_CHANNEL_ID = 0

try:
    VOICE_CHANNEL_ID = int(os.getenv("VOICE_CHANNEL_ID", "0"))
except ValueError:
    VOICE_CHANNEL_ID = 0

try:
    MUTED_ROLE_ID = int(os.getenv("MUTED_ROLE_ID", "0"))
except ValueError:
    MUTED_ROLE_ID = 0

DB_PATH = os.getenv("DB_PATH", "moderation.db")


# ============================================================
# DISCORD
# ============================================================

intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.voice_states = True

bot = commands.Bot(
    command_prefix=".",
    intents=intents,
    help_command=None
)


# ============================================================
# VERİTABANI
# ============================================================

def db_connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = db_connect()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS muted_users (
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            reason TEXT,
            PRIMARY KEY (guild_id, user_id)
        )
    """)

    conn.commit()
    conn.close()


def save_mute(guild_id, user_id, reason):
    conn = db_connect()

    conn.execute(
        """
        INSERT OR REPLACE INTO muted_users
        (guild_id, user_id, reason)
        VALUES (?, ?, ?)
        """,
        (
            str(guild_id),
            str(user_id),
            reason
        )
    )

    conn.commit()
    conn.close()


def is_muted(guild_id, user_id):
    conn = db_connect()

    result = conn.execute(
        """
        SELECT user_id
        FROM muted_users
        WHERE guild_id = ? AND user_id = ?
        """,
        (
            str(guild_id),
            str(user_id)
        )
    ).fetchone()

    conn.close()

    return result is not None


# ============================================================
# KÜFÜR FİLTRESİ
# ============================================================

BAD_WORDS = {
    "amk",
    "aq",
    "mk",
    "sik",
    "sikerim",
    "sikeyim",
    "siktir",
    "siktirgit",
    "siktir git",
    "yarrak",
    "yarak",
    "piç",
    "pic",
    "orospu",
    "orospucocu",
    "orospuçocu",
    "oç",
    "oc",
    "ibne",
    "pezevenk",
    "göt",
    "got",
    "götveren",
    "gotveren",
    "ananı",
    "anani",
    "anan",
    "avradını",
    "avradini",
    "sürtük",
    "surtuk",
    "kahpe",
    "dalyarak",
    "dangalak",
    "gerizekalı",
    "gerizekali",
    "salak",
    "aptal",
    "mal",
    "şerefsiz",
    "serefsiz",
    "haysiyetsiz",
}


def normalize_text(text):
    text = text.lower()

    replacements = {
        "ı": "i",
        "ş": "s",
        "ğ": "g",
        "ü": "u",
        "ö": "o",
        "ç": "c",

        "@": "a",
        "1": "i",
        "3": "e",
        "4": "a",
        "5": "s",
        "0": "o",
    }

    for old, new in replacements.items():
        text = text.replace(old, new)

    text = re.sub(r"[\W_]+", " ", text)

    return text


def contains_bad_word(text):
    normalized = normalize_text(text)

    for word in BAD_WORDS:
        normalized_word = normalize_text(word)

        pattern = rf"(?<!\w){re.escape(normalized_word)}(?!\w)"

        if re.search(pattern, normalized):
            return True, word

    return False, None


# ============================================================
# REKLAM TESPİTİ
# ============================================================

INVITE_PATTERNS = [
    r"discord\.gg/",
    r"discord\.com/invite/",
    r"discordapp\.com/invite/",
    r"discord\.me/",
    r"discord\.io/",
    r"discord\.li/",
    r"discord\.link/",
]


def contains_server_ad(text):
    text = text.lower()

    for pattern in INVITE_PATTERNS:
        if re.search(pattern, text):
            return True

    return False


# ============================================================
# LOG
# ============================================================

async def send_log(
    guild,
    title,
    description,
    color=discord.Color.red()
):
    if not LOG_CHANNEL_ID:
        return

    channel = guild.get_channel(LOG_CHANNEL_ID)

    if channel is None:
        return

    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=discord.utils.utcnow()
    )

    embed.set_footer(
        text=f"{guild.name} • Moderasyon"
    )

    try:
        await channel.send(embed=embed)
    except discord.HTTPException:
        pass


# ============================================================
# MUTED ROLÜ
# ============================================================

async def give_muted_role(member):
    if not MUTED_ROLE_ID:
        return False

    role = member.guild.get_role(MUTED_ROLE_ID)

    if role is None:
        return False

    try:
        if role not in member.roles:
            await member.add_roles(
                role,
                reason="Sunucu reklamı"
            )

        return True

    except discord.Forbidden:
        return False

    except discord.HTTPException:
        return False


# ============================================================
# YENİ ÜYE
# ============================================================

@bot.event
async def on_member_join(member):

    if is_muted(
        member.guild.id,
        member.id
    ):

        # Yönetici olduysa muted verme
        if member.guild_permissions.administrator:
            return

        success = await give_muted_role(member)

        if success:
            await send_log(
                member.guild,
                "🔇 Kalıcı Mute Geri Verildi",
                (
                    f"**Kullanıcı:** {member.mention}\n"
                    f"**ID:** `{member.id}`\n"
                    f"**Sebep:** Daha önce sunucu reklamı"
                ),
                discord.Color.orange()
            )


# ============================================================
# MESAJ KONTROLÜ
# ============================================================

@bot.event
async def on_message(message):

    if message.author.bot:
        return

    if message.guild is None:
        return

    member = message.author

    # ========================================================
    # YÖNETİCİLER MUAF
    # ========================================================

    if member.guild_permissions.administrator:
        await bot.process_commands(message)
        return

    # ========================================================
    # REKLAM
    # ========================================================

    if contains_server_ad(message.content):

        try:
            await message.delete()
        except (
            discord.Forbidden,
            discord.NotFound,
            discord.HTTPException
        ):
            pass

        save_mute(
            message.guild.id,
            member.id,
            "Sunucu reklamı"
        )

        muted = await give_muted_role(member)

        embed = discord.Embed(
            title="📢 Sunucu Reklamı Engellendi",
            description=(
                f"{member.mention} sunucu reklamı yaptığı için "
                f"mesajı silindi ve **kalıcı olarak susturuldu.**"
            ),
            color=discord.Color.dark_red()
        )

        if not muted:
            embed.add_field(
                name="⚠️ Uyarı",
                value=(
                    "Muted rolü verilemedi. "
                    "Botun rolünün `Muted` rolünden yukarıda "
                    "olduğunu kontrol et."
                ),
                inline=False
            )

        try:
            await message.channel.send(
                embed=embed,
                delete_after=6
            )
        except discord.HTTPException:
            pass

        await send_log(
            message.guild,
            "📢 SUNUCU REKLAMI",
            (
                f"**Kullanıcı:** {member.mention}\n"
                f"**ID:** `{member.id}`\n"
                f"**Kanal:** {message.channel.mention}\n"
                f"**İşlem:** Kalıcı mute\n\n"
                f"**Mesaj:**\n"
                f"```{message.content[:900]}```"
            ),
            discord.Color.dark_red()
        )

        return

    # ========================================================
    # KÜFÜR
    # ========================================================

    bad, detected = contains_bad_word(
        message.content
    )

    if bad:

        try:
            await message.delete()
        except (
            discord.Forbidden,
            discord.NotFound,
            discord.HTTPException
        ):
            pass

        try:
            await message.channel.send(
                f"🚫 {member.mention} küfürlü mesajın silindi.",
                delete_after=5
            )
        except discord.HTTPException:
            pass

        await send_log(
            message.guild,
            "🚫 KÜFÜR ENGELLENDİ",
            (
                f"**Kullanıcı:** {member.mention}\n"
                f"**ID:** `{member.id}`\n"
                f"**Kanal:** {message.channel.mention}\n"
                f"**Tespit:** `{detected}`\n\n"
                f"**Mesaj:**\n"
                f"```{message.content[:900]}```"
            ),
            discord.Color.orange()
        )

        return

    # ========================================================
    # KALICI MUTELİ KULLANICI
    # ========================================================

    if is_muted(
        message.guild.id,
        member.id
    ):

        try:
            await message.delete()
        except (
            discord.Forbidden,
            discord.NotFound,
            discord.HTTPException
        ):
            pass

        return

    await bot.process_commands(message)


# ============================================================
# SES KANALI
# ============================================================

async def connect_to_voice():

    await bot.wait_until_ready()

    while not bot.is_closed():

        try:

            if not VOICE_CHANNEL_ID:
                await asyncio.sleep(30)
                continue

            target_channel = None

            for guild in bot.guilds:

                channel = guild.get_channel(
                    VOICE_CHANNEL_ID
                )

                if isinstance(
                    channel,
                    (
                        discord.VoiceChannel,
                        discord.StageChannel
                    )
                ):
                    target_channel = channel
                    break

            if target_channel is None:
                print(
                    "⚠️ Belirlenen ses kanalı bulunamadı."
                )

                await asyncio.sleep(30)
                continue

            voice_client = target_channel.guild.voice_client

            if voice_client is None:

                try:
                    await target_channel.connect(
                        self_deaf=True,
                        self_mute=True
                    )

                    print(
                        f"🔊 Ses kanalına bağlandı: "
                        f"{target_channel.name}"
                    )

                except discord.ClientException:
                    pass

                except discord.HTTPException as error:
                    print(
                        f"⚠️ Ses bağlantı hatası: {error}"
                    )

            elif voice_client.channel != target_channel:

                try:
                    await voice_client.move_to(
                        target_channel
                    )

                except discord.HTTPException:
                    pass

            await asyncio.sleep(20)

        except Exception as error:

            print(
                f"⚠️ Ses sistemi hatası: {error}"
            )

            await asyncio.sleep(20)


# ============================================================
# READY
# ============================================================

@bot.event
async def on_ready():

    init_db()

    print(
        "========================================"
    )

    print(
        f"🤖 Bot: {bot.user}"
    )

    print(
        "🛡️ Moderasyon sistemi aktif"
    )

    print(
        "🚫 Küfür filtresi aktif"
    )

    print(
        "📢 Reklam koruması aktif"
    )

    print(
        "🔇 Kalıcı mute sistemi aktif"
    )

    print(
        "🔊 Ses kanalı sistemi aktif"
    )

    print(
        "========================================"
    )

    # Ses bağlantısını sadece bir kere başlat
    if not hasattr(bot, "voice_task_started"):

        bot.voice_task_started = True

        bot.loop.create_task(
            connect_to_voice()
        )


# ============================================================
# YARDIM
# ============================================================

@bot.command(
    name="yardım",
    aliases=["yardim", "help"]
)
async def help_command(ctx):

    embed = discord.Embed(
        title="🛡️ Moderasyon Botu",
        description=(
            "Sunucuyu otomatik olarak koruyan "
            "moderasyon sistemi."
        ),
        color=discord.Color.blurple()
    )

    embed.add_field(
        name="🚫 Küfür Koruması",
        value=(
            "Küfür içeren mesajlar otomatik silinir."
        ),
        inline=False
    )

    embed.add_field(
        name="📢 Reklam Koruması",
        value=(
            "Discord sunucu reklamları silinir "
            "ve kullanıcı kalıcı olarak susturulur."
        ),
        inline=False
    )

    embed.add_field(
        name="📝 Log",
        value=(
            "Moderasyon işlemleri belirlediğin "
            "log kanalına gönderilir."
        ),
        inline=False
    )

    embed.add_field(
        name="🔊 Ses",
        value=(
            "Bot belirlediğin ses kanalında sürekli "
            "bulunmaya çalışır."
        ),
        inline=False
    )

    embed.set_footer(
        text="Stalin Moderation ❤️"
    )

    await ctx.send(embed=embed)


# ============================================================
# BAŞLAT
# ============================================================

if __name__ == "__main__":

    if not TOKEN:

        raise SystemExit(
            "❌ DISCORD_TOKEN bulunamadı!"
        )

    init_db()

    bot.run(TOKEN)
