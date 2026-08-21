# -*- coding: utf-8 -*-

import os
import re
import sqlite3
import discord
from discord.ext import commands

# ============================================================
# AYARLAR
# ============================================================

TOKEN = os.getenv("DISCORD_TOKEN")

# Railway Variables kısmına yazılabilir.
# Örn: LOG_CHANNEL_ID=123456789012345678
try:
    LOG_CHANNEL_ID = int(os.getenv("LOG_CHANNEL_ID", "0"))
except ValueError:
    LOG_CHANNEL_ID = 0

DB_PATH = os.getenv("DB_PATH", "moderation.db")


# ============================================================
# DISCORD AYARLARI
# ============================================================

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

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


def is_permanently_muted(guild_id, user_id):
    conn = db_connect()

    row = conn.execute(
        """
        SELECT user_id
        FROM muted_users
        WHERE guild_id = ? AND user_id = ?
        """,
        (str(guild_id), str(user_id))
    ).fetchone()

    conn.close()

    return row is not None


def save_permanent_mute(guild_id, user_id, reason):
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


# ============================================================
# KÜFÜR LİSTESİ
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
        "İ": "i",
        "ş": "s",
        "Ş": "s",
        "ğ": "g",
        "Ğ": "g",
        "ü": "u",
        "Ü": "u",
        "ö": "o",
        "Ö": "o",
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

    # Harflerin arasına boşluk koyarak küfür engellemeyi aşmayı zorlaştırır.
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
# DISCORD REKLAM TESPİTİ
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
    text_lower = text.lower()

    for pattern in INVITE_PATTERNS:
        if re.search(pattern, text_lower):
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
        text=f"{guild.name} • Moderasyon Log"
    )

    try:
        await channel.send(embed=embed)
    except discord.HTTPException:
        pass


# ============================================================
# MESAJ DENETLEME
# ============================================================

@bot.event
async def on_message(message: discord.Message):

    # Botların mesajlarını kontrol etme
    if message.author.bot:
        return

    # DM'leri kontrol etme
    if message.guild is None:
        return

    member = message.author

    # ========================================================
    # YÖNETİCİLERİ KORU
    # ========================================================

    if member.guild_permissions.administrator:
        await bot.process_commands(message)
        return

    # ========================================================
    # KÜFÜR KONTROLÜ
    # ========================================================

    has_bad, detected_word = contains_bad_word(
        message.content
    )

    if has_bad:

        try:
            await message.delete()
        except discord.Forbidden:
            pass
        except discord.NotFound:
            pass

        embed = discord.Embed(
            title="🚫 Küfür Engellendi",
            description=(
                f"{member.mention} mesajın otomatik olarak silindi.\n\n"
                f"**Tespit edilen ifade:** `{detected_word}`"
            ),
            color=discord.Color.red()
        )

        try:
            warning = await message.channel.send(
                embed=embed,
                delete_after=5
            )
        except discord.HTTPException:
            pass

        await send_log(
            message.guild,
            "🚫 Küfürlü Mesaj Silindi",
            (
                f"**Kullanıcı:** {member.mention}\n"
                f"**Kullanıcı ID:** `{member.id}`\n"
                f"**Kanal:** {message.channel.mention}\n"
                f"**Tespit:** `{detected_word}`\n\n"
                f"**Mesaj:**\n"
                f"```{message.content[:900]}```"
            ),
            discord.Color.orange()
        )

        return

    # ========================================================
    # SUNUCU REKLAMI KONTROLÜ
    # ========================================================

    if contains_server_ad(message.content):

        try:
            await message.delete()
        except discord.Forbidden:
            pass
        except discord.NotFound:
            pass

        # Veritabanına kalıcı mute kaydı
        save_permanent_mute(
            message.guild.id,
            member.id,
            "Sunucu reklamı"
        )

        # ----------------------------------------------------
        # KALICI MUTE
        #
        # Discord timeout özelliği maksimum 28 gündür.
        # Bu nedenle "sınırsız" mute için Discord'un
        # iletişim kısıtlamasını kullanıyoruz.
        # ----------------------------------------------------

        try:
            await member.timeout(
                None,
                reason="Sunucu reklamı"
            )
        except discord.HTTPException:
            pass

        # Kullanıcıya timeout uygulanamıyorsa rol sistemi
        # kullanılabilir. Bunun için sunucuda Discord'un
        # timeout/rol izinlerinin doğru olması gerekir.

        embed = discord.Embed(
            title="📢 Sunucu Reklamı Engellendi",
            description=(
                f"{member.mention} sunucu reklamı yaptığı için "
                f"mesajı silindi ve susturuldu."
            ),
            color=discord.Color.dark_red()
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
            "📢 Sunucu Reklamı",
            (
                f"**Kullanıcı:** {member.mention}\n"
                f"**Kullanıcı ID:** `{member.id}`\n"
                f"**Kanal:** {message.channel.mention}\n"
                f"**İşlem:** Kalıcı moderasyon kaydı\n\n"
                f"**Mesaj:**\n"
                f"```{message.content[:900]}```"
            ),
            discord.Color.dark_red()
        )

        return

    # ========================================================
    # DAHA ÖNCE REKLAM NEDENİYLE MUTE EDİLMİŞ Mİ?
    # ========================================================

    if is_permanently_muted(
        message.guild.id,
        member.id
    ):

        try:
            await message.delete()
        except discord.Forbidden:
            pass
        except discord.NotFound:
            pass

        return

    await bot.process_commands(message)


# ============================================================
# READY
# ============================================================

@bot.event
async def on_ready():

    init_db()

    print(
        f"========================================\n"
        f"✅ Bot aktif!\n"
        f"🤖 Bot: {bot.user}\n"
        f"🛡️ Moderasyon sistemi aktif\n"
        f"📢 Reklam koruması aktif\n"
        f"🚫 Küfür filtresi aktif\n"
        f"========================================"
    )


# ============================================================
# BASİT YARDIM KOMUTU
# ============================================================

@bot.command(name="yardım", aliases=["yardim", "help"])
async def help_command(ctx):

    embed = discord.Embed(
        title="🛡️ Moderasyon Botu",
        description=(
            "Sunucuyu otomatik olarak kötü içerik ve "
            "sunucu reklamlarından korur."
        ),
        color=discord.Color.blurple()
    )

    embed.add_field(
        name="🚫 Küfür Koruması",
        value=(
            "Küfürlü mesajlar otomatik olarak silinir."
        ),
        inline=False
    )

    embed.add_field(
        name="📢 Reklam Koruması",
        value=(
            "Discord sunucu reklamları otomatik olarak silinir "
            "ve reklam yapan kullanıcıya işlem uygulanır."
        ),
        inline=False
    )

    embed.add_field(
        name="📝 Log",
        value=(
            "Silinen mesajlar ve reklam işlemleri "
            "belirlediğin log kanalına gönderilir."
        ),
        inline=False
    )

    embed.set_footer(
        text="Stalin Moderation • Otomatik Koruma"
    )

    await ctx.send(embed=embed)


# ============================================================
# BOTU BAŞLAT
# ============================================================

if __name__ == "__main__":

    if not TOKEN:
        raise SystemExit(
            "❌ DISCORD_TOKEN Railway Variables kısmında yok!"
        )

    init_db()

    bot.run(TOKEN)
