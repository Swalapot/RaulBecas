"""
Copyright © Krypton 2019-Present - https://github.com/kkrypt0nn
Description:
A simple template to start your own Discord bot.

Modified: Added the *join voice command, hybrid commands (prefix + slash),
private notices for slash commands, and the *di / *reaccion owner commands.
"""

import shutil
import os
import ctypes.util
import subprocess

import httpx
import tempfile
import json
import logging
import platform
import random
import glob
import sys
import edge_tts

from fishaudio import AsyncFishAudio
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands, tasks
from discord.ext.commands import Context
from dotenv import load_dotenv
from pathlib import Path
from database import DatabaseManager

load_dotenv()

# Setup bot intents
intents = discord.Intents.default()

# Required for prefix commands such as *join
intents.message_content = True

print("Opus detectado:", ctypes.util.find_library("opus"))
print("FFmpeg detectado:", shutil.which("ffmpeg"))
print("LD_LIBRARY_PATH:", os.getenv("LD_LIBRARY_PATH"))


# Logging formatter
class LoggingFormatter(logging.Formatter):
    black = "\x1b[30m"
    red = "\x1b[31m"
    green = "\x1b[32m"
    yellow = "\x1b[33m"
    blue = "\x1b[34m"
    gray = "\x1b[38m"
    reset = "\x1b[0m"
    bold = "\x1b[1m"

    COLORS = {
        logging.DEBUG: gray + bold,
        logging.INFO: blue + bold,
        logging.WARNING: yellow + bold,
        logging.ERROR: red,
        logging.CRITICAL: red + bold,
    }

    def format(self, record):
        log_color = self.COLORS.get(record.levelno, self.reset)

        log_format = (
            "(black){asctime}(reset) "
            "(levelcolor){levelname:<8}(reset) "
            "(green){name}(reset) {message}"
        )

        log_format = log_format.replace("(black)", self.black + self.bold)
        log_format = log_format.replace("(reset)", self.reset)
        log_format = log_format.replace("(levelcolor)", log_color)
        log_format = log_format.replace("(green)", self.green + self.bold)

        formatter = logging.Formatter(log_format, "%Y-%m-%d %H:%M:%S", style="{")
        return formatter.format(record)


logger = logging.getLogger("discord_bot")
logger.setLevel(logging.INFO)

# Console handler
console_handler = logging.StreamHandler()
console_handler.setFormatter(LoggingFormatter())

# File handler
file_handler = logging.FileHandler(filename="discord.log", encoding="utf-8", mode="w")

file_handler_formatter = logging.Formatter(
    "[{asctime}] [{levelname:<8}] {name}: {message}", "%Y-%m-%d %H:%M:%S", style="{"
)

file_handler.setFormatter(file_handler_formatter)

# Add handlers
if not logger.handlers:
    logger.addHandler(console_handler)
    logger.addHandler(file_handler)


class DiscordBot(commands.Bot):
    def __init__(self) -> None:
        super().__init__(
            command_prefix=commands.when_mentioned_or(os.getenv("PREFIX", "*")),
            intents=intents,
            help_command=None,
        )

        self.logger = logger
        self.database = None
        self.bot_prefix = os.getenv("PREFIX", "*")
        self.invite_link = os.getenv("INVITE_LINK")

    async def init_db(self) -> None:
        base_path = os.path.realpath(os.path.dirname(__file__))

        async with aiosqlite.connect(f"{base_path}/database/database.db") as db:
            with open(f"{base_path}/database/schema.sql", encoding="utf-8") as file:
                await db.executescript(file.read())

            await db.commit()

    async def load_cogs(self) -> None:
        """
        Load all extensions from the cogs directory.
        """
        cogs_path = os.path.join(os.path.realpath(os.path.dirname(__file__)), "cogs")

        if not os.path.isdir(cogs_path):
            self.logger.warning("The cogs directory does not exist.")
            return

        for file in os.listdir(cogs_path):
            if file.endswith(".py") and not file.startswith("_"):
                extension = file[:-3]

                try:
                    await self.load_extension(f"cogs.{extension}")
                    self.logger.info(f"Loaded extension '{extension}'")
                except Exception as e:
                    self.logger.error(
                        f"Failed to load extension {extension}: {type(e).__name__}: {e}"
                    )

    @tasks.loop(minutes=1.0)
    async def status_task(self) -> None:
        """
        Change the bot's activity status every minute.
        """
        statuses = ["contigo", "tu madre", "al teto contigo"]

        await self.change_presence(activity=discord.Game(random.choice(statuses)))

    @status_task.before_loop
    async def before_status_task(self) -> None:
        """
        Wait until the bot is ready before starting the task.
        """
        await self.wait_until_ready()

    async def setup_hook(self) -> None:
        # Buscar Opus automáticamente en las rutas de Nix/Replit.
        if discord.opus.is_loaded():
            self.logger.info("Opus is already loaded")
        else:
            candidates = (
                glob.glob("/nix/store/*-libopus-*/lib/libopus.so.0")
                + glob.glob("/nix/store/*-libopus-*/lib/libopus.so")
                + glob.glob("/nix/store/*-libopus-*/lib/libopus.so.*")
            )

            opus_loaded = False

            for opus_path in dict.fromkeys(candidates):
                try:
                    discord.opus.load_opus(opus_path)
                    self.logger.info(f"Opus loaded successfully: {opus_path}")
                    opus_loaded = True
                    break
                except OSError as error:
                    self.logger.warning(
                        f"Could not load Opus from {opus_path}: {error}"
                    )

            if not opus_loaded:
                self.logger.error(
                    f"Could not load Opus. Found {len(candidates)} candidate files."
                )

        await self.init_db()
        await self.load_cogs()

        try:
            await self.tree.sync()
            self.logger.info("Slash commands synced")
        except Exception:
            self.logger.exception("Could not sync slash commands")

        if not self.status_task.is_running():
            self.status_task.start()

        self.database = DatabaseManager(
            connection=await aiosqlite.connect(
                f"{os.path.realpath(os.path.dirname(__file__))}/database/database.db"
            )
        )

    async def on_message(self, message: discord.Message) -> None:
        """
        Process messages and prefix commands.
        """
        if message.author.bot:
            return

        await self.process_commands(message)

    async def on_command_completion(self, context: Context) -> None:
        """
        Log commands that complete successfully.
        """
        command_name = context.command.qualified_name

        if context.guild is not None:
            self.logger.info(
                f"Executed {command_name} command in "
                f"{context.guild.name} (ID: {context.guild.id}) "
                f"by {context.author} (ID: {context.author.id})"
            )
        else:
            self.logger.info(
                f"Executed {command_name} command by "
                f"{context.author} (ID: {context.author.id}) in DMs"
            )

    async def on_command_error(self, context: Context, error) -> None:
        """
        Handle common command errors.
        """
        if isinstance(error, commands.CommandNotFound):
            return

        if isinstance(error, commands.CommandOnCooldown):
            minutes, seconds = divmod(error.retry_after, 60)
            hours, minutes = divmod(minutes, 60)
            hours = hours % 24

            embed = discord.Embed(
                description=(
                    "**Please slow down** - You can use this "
                    "command again in "
                    f"{round(hours)} hours "
                    f"{round(minutes)} minutes "
                    f"{round(seconds)} seconds."
                ),
                color=0xE02B2B,
            )

            await context.send(embed=embed)

        elif isinstance(error, commands.NotOwner):
            embed = discord.Embed(
                description="You are not the owner of the bot!", color=0xE02B2B
            )

            await context.send(embed=embed)

            if context.guild:
                self.logger.warning(
                    f"{context.author} tried to execute an owner-only "
                    f"command in {context.guild.name}."
                )

        elif isinstance(error, commands.MissingPermissions):
            embed = discord.Embed(
                description=(
                    "You are missing the permission(s) `"
                    + ", ".join(error.missing_permissions)
                    + "` to execute this command!"
                ),
                color=0xE02B2B,
            )

            await context.send(embed=embed)

        elif isinstance(error, commands.BotMissingPermissions):
            embed = discord.Embed(
                description=(
                    "I am missing the permission(s) `"
                    + ", ".join(error.missing_permissions)
                    + "` to fully perform this command!"
                ),
                color=0xE02B2B,
            )

            await context.send(embed=embed)

        elif isinstance(error, commands.CheckFailure):
            embed = discord.Embed(
                description="No tienes permiso para usar este comando ❌",
                color=0xE02B2B,
            )

            await context.send(embed=embed)

        elif isinstance(error, commands.MissingRequiredArgument):
            embed = discord.Embed(
                title="Error!",
                description=str(error).capitalize(),
                color=0xE02B2B,
            )

            await context.send(embed=embed)

        else:
            self.logger.error(f"Command error: {type(error).__name__}: {error}")


bot = DiscordBot()


async def aviso(ctx, texto: str, segundos: int = 6):
    """Privado en slash (ephemeral); en prefijo se borra solo."""
    if ctx.interaction:
        await ctx.send(texto, ephemeral=True)
    else:
        await ctx.send(texto, delete_after=segundos)


ALLOWED_IDS = {
    1070001381215309834,  # Kris
    1070961878819426374,  # Olmo
    1213974183478820884,  # Miguel
    1248712014226784426,  # Boris
    1521216808030306515,  # Adan
    1547974002398593034,  # Noobertz 2 cuenta
    1460730254606995537,  # Noobertz principal
    1367442657525104670,  # cristi
    1441172524523065485,  # YO.
}


def es_permitido():
    """Deja pasar a los IDs de la lista y al dueño del bot."""

    async def predicate(ctx: Context) -> bool:
        return ctx.author.id in ALLOWED_IDS or await ctx.bot.is_owner(ctx.author)

    return commands.check(predicate)


# ============================================================
# TTS-IA COMMAND (fish)
# *tts-ia trump hola  |  /tts-ia personaje:Donald Trump texto:hola
# ============================================================


# Voces disponibles: nombre corto -> reference_id de Fish Audio.
# Para añadir una, solo tienes que poner aquí su ID (sale sola en las sugerencias).
VOCES_FISH = {
    "trump": "7bade2ff83cb45bca7abb8cd65b2545b",  # Donald Trump
    "raul": "00d0eb489f0543978ef7047675b158fe",  # Raúl Becas
}


@bot.hybrid_command(name="tts-ia")
@app_commands.describe(
    personaje="Voz a usar (o pega el ID de cualquier voz de Fish Audio)",
    texto="Lo que quieres que diga",
)
async def tts_ia(ctx, personaje: str, *, texto: str):
    """Genera voz con Fish Audio y la reproduce en Discord."""

    # Evita que el slash caduque mientras se genera el audio.
    await ctx.defer(ephemeral=True)

    if ctx.guild is None:
        await aviso(ctx, "Este comando solo funciona en un servidor ermano")
        return

    if not ctx.author.voice or not ctx.author.voice.channel:
        await aviso(ctx, "ENTRA EN UN CANAL PRIMERO SIX SEVEN")
        return

    if len(texto) > 500:
        await aviso(
            ctx, "Máximo 500 caracteres por mensaje porfavor que me cuesta dinero"
        )
        return

    api_key = os.getenv("FISH_API_KEY")
    if not api_key:
        await aviso(ctx, "Falta configurar FISH_API_KEY en Secrets sorry")
        return

    # Resolver la voz: nombre de la lista o un ID de Fish Audio (32 caracteres hex).
    clave = personaje.lower().strip()
    if clave in VOCES_FISH:
        reference_id = VOCES_FISH[clave]
    elif len(clave) == 32 and all(c in "0123456789abcdef" for c in clave):
        reference_id = clave
    else:
        await aviso(
            ctx,
            "Esa voz no existe ermano. Opciones: "
            + ", ".join(VOCES_FISH)
            + " (o pega un ID de Fish Audio)",
            segundos=12,
        )
        return

    print(
        f"[tts-ia] {ctx.author} ({ctx.author.id}) | voz: {personaje} | {texto}",
        flush=True,
    )

    canal = ctx.author.voice.channel
    voz = ctx.guild.voice_client

    try:
        if voz is None:
            voz = await canal.connect()
        elif voz.channel != canal:
            await voz.move_to(canal)

        await aviso(ctx, "Generando el audio con el fish... :P", segundos=15)

        # Generar audio usando la voz publicada de Raúl Becas.
        async with httpx.AsyncClient(timeout=90) as client:
            respuesta = await client.post(
                "https://api.fish.audio/v1/tts",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "model": "s2.1-pro-free",
                },
                json={
                    "text": texto,
                    "reference_id": reference_id,
                    "format": "mp3",
                },
            )

            respuesta.raise_for_status()
            audio = respuesta.content

        # Guardar el resultado para reproducirlo con FFmpeg.
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as archivo:
            ruta = archivo.name
            archivo.write(audio)

        if voz.is_playing():
            voz.stop()

        fuente = discord.FFmpegPCMAudio(ruta)

        def al_terminar(error):
            if error:
                logger.error(f"Error al reproducir(pablo y carlos) fish: {error}")

            try:
                os.remove(ruta)
            except OSError:
                pass

        voz.play(fuente, after=al_terminar)

    except Exception as error:
        logger.exception("Error en el comando tts-ia")
        await aviso(
            ctx,
            f"Error con fish: `{type(error).__name__}`. "
            "Dile a swalapot que mire los logs",
            segundos=15,
        )


@tts_ia.autocomplete("personaje")
async def tts_ia_autocomplete(interaction: discord.Interaction, current: str):
    """Sugiere las voces de la lista, pero deja escribir cualquier ID."""
    current = current.lower().strip()
    return [
        app_commands.Choice(name=nombre.capitalize(), value=nombre)
        for nombre in VOCES_FISH
        if current in nombre
    ][:25]


# ============================================================
# TTS COMMAND (Edge TTS)
# *tts hola  |  /tts hola
# ============================================================


@bot.hybrid_command(name="tts")
async def tts(ctx, *, texto: str):
    """Lee un texto en voz alta en el canal de voz."""
    await ctx.defer(ephemeral=True)

    if ctx.guild is None:
        await aviso(ctx, "Este comando solo funciona en un servidor ermano")
        return

    if not ctx.author.voice or not ctx.author.voice.channel:
        await aviso(ctx, "Como quieres que haga eso si nisiquiera estas un vc")
        return

    if len(texto) > 500:
        await aviso(ctx, "El texto es demasiado largo (max: 500 caracteres)")
        return

    canal = ctx.author.voice.channel
    voz = ctx.guild.voice_client

    # Conectarse al canal del usuario o moverse a él.
    if voz is None:
        voz = await canal.connect()
    elif voz.channel != canal:
        await voz.move_to(canal)

    archivo = tempfile.NamedTemporaryFile(
        suffix=".mp3",
        prefix="discord_tts_",
        delete=False,
    )
    ruta = archivo.name
    archivo.close()

    try:
        comunicador = edge_tts.Communicate(
            texto,
            voice="es-ES-AlvaroNeural",
        )
        await comunicador.save(ruta)

        if voz.is_playing():
            voz.stop()

        fuente = discord.FFmpegPCMAudio(ruta)

        def al_terminar(error):
            if error:
                logger.error(f"Error reproduciendo TTS: {error}")

            try:
                os.remove(ruta)
            except OSError:
                pass

        voz.play(fuente, after=al_terminar)
        await aviso(ctx, "🗣️ ¡Vale, voy a decirlo!")

    except Exception as error:
        try:
            os.remove(ruta)
        except OSError:
            pass

        logger.exception("Error al generar o reproducir TTS")
        await aviso(
            ctx,
            f"No he podido reproducir el texto: `{type(error).__name__}`",
            segundos=15,
        )


# ============================================================
# JOIN VOICE COMMAND
# Usage: *join
# ============================================================


@bot.command(name="join")
async def join(ctx: commands.Context):
    """
    Join the voice channel that the command author is in.
    """
    # The command must be used in a server
    if ctx.guild is None:
        await ctx.send("Este comando solo se puede usar en un server")
        return

    # Check whether the author is connected to voice
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Como quieres que me una si tu nisiquiera estas unido bro")
        return

    # Get the author's current voice channel
    channel = ctx.author.voice.channel

    try:
        # If the bot is already connected to voice
        if ctx.voice_client is not None:
            # It is already in the correct channel
            if ctx.voice_client.channel == channel:
                await ctx.send(f"Ya estoy en {channel.mention}")
                return

            # Move the bot to the author's channel
            await ctx.voice_client.move_to(channel)

            await ctx.send(f"Me movi a {channel.mention}!")
            return

        # Connect to the author's voice channel
        await channel.connect()

        await ctx.send(f"M-m-me he unido >w< {channel.mention}")

    except discord.Forbidden:
        await ctx.send(
            "No tengo permisos para hacer esoVC Mira mis permisos del servidor"
        )

    except discord.ClientException as e:
        await ctx.send(f"No pude meterla (no me pude meter al vc): {e}")

    except discord.HTTPException as e:
        await ctx.send(f"Ha habido un error: {e}")


# ============================================================
# MP3 COMMAND
# Usage: /mp3 archivo:<audio>  |  *mp3 con un audio adjunto
# ============================================================


@bot.hybrid_command(name="mp3")
async def mp3(ctx: commands.Context, archivo: discord.Attachment):
    """Reproduce un archivo de audio en tu canal de voz."""
    # Respuestas privadas en slash para que no las vea todo el mundo.
    await ctx.defer(ephemeral=True)

    # Only works in a server
    if ctx.guild is None:
        await aviso(ctx, "Este comando solo funciona en un servidor ermano")
        return

    attachment = archivo
    extension = os.path.splitext(attachment.filename)[1].lower()

    # Common audio formats supported by FFmpeg
    audio_extensions = {
        ".mp3",
        ".wav",
        ".ogg",
        ".opus",
        ".m4a",
        ".aac",
        ".flac",
        ".wma",
        ".aiff",
        ".aif",
        ".webm",
        ".weba",
        ".mka",
        ".mp2",
        ".amr",
        ".3gp",
    }

    if extension not in audio_extensions:
        await aviso(
            ctx,
            "Ese formato no se puede poner :3 "
            "Prueba con MP3, WAV, OGG, M4A, FLAC u otro formato compatible :3",
            segundos=10,
        )
        return

    # Limit file size to 50 MB
    if attachment.size > 50 * 1024 * 1024:
        await aviso(ctx, "El archivo no puede pesar más que pablo (50 MB)")
        return

    # The user must be connected to a voice channel
    if not ctx.author.voice or not ctx.author.voice.channel:
        await aviso(ctx, "Entra primero en un canal de voz y vuelve a intentarlo")
        return

    channel = ctx.author.voice.channel
    voice = ctx.guild.voice_client

    # Don't interrupt audio that is already playing
    if voice and (voice.is_playing() or voice.is_paused()):
        await aviso(ctx, "Ya estoy reproduciendome, espera a que termine bebe.")
        return

    audio_path = None

    try:
        # Connect to the user's voice channel if necessary
        if voice is None:
            voice = await channel.connect()
        elif voice.channel != channel:
            await voice.move_to(channel)

        # Save the attachment temporarily
        with tempfile.NamedTemporaryFile(
            prefix="discord_audio_", suffix=extension, delete=False
        ) as temp:
            audio_path = temp.name

        await attachment.save(audio_path)

        # FFmpeg converts the file into audio Discord can transmit
        source = discord.FFmpegPCMAudio(audio_path, options="-vn")

        # Delete the temporary file when playback finishes
        def after_playback(error):
            try:
                os.remove(audio_path)
            except OSError:
                pass

            if error:
                bot.logger.error("Audio playback error: %s", error)

        voice.play(source, after=after_playback)

        await aviso(
            ctx,
            f"🔊 Reproduciendome con **{attachment.filename}** en {channel.mention}.",
            segundos=10,
        )

    except Exception as error:
        # Clean up if playback could not start
        if audio_path and os.path.exists(audio_path):
            try:
                os.remove(audio_path)
            except OSError:
                pass

        bot.logger.exception("Could not play attached audio")

        await aviso(
            ctx,
            "❌ No he podido reproducirme. "
            "Comprueba que FFmpeg está instalado y que tengo "
            "permisos para conectarme al canal de voz.",
            segundos=15,
        )


# ============================================================
# DI / REACCION (dueño del bot + IDs de ALLOWED_IDS)
# Usage: *di hola  |  *reaccion 😂 🔥  (también con /)
# ============================================================


@bot.hybrid_command(name="di")
@es_permitido()
async def di(ctx, *, texto: str):
    """Envía un mensaje a través del bot."""
    sin_menciones = discord.AllowedMentions.none()

    if ctx.interaction:
        await ctx.defer(ephemeral=True)
        await ctx.channel.send(texto, allowed_mentions=sin_menciones)
        await ctx.send("Enviaoh", ephemeral=True)
    else:
        # Borra tu mensaje para que parezca que habla solo el bot.
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass
        await ctx.channel.send(texto, allowed_mentions=sin_menciones)


@bot.hybrid_command(name="reaccion")
@es_permitido()
async def reaccion(ctx, *, emojis: str):
    """Reacciona al mensaje más reciente del canal (puedes poner varios emojis)."""
    if ctx.interaction:
        await ctx.defer(ephemeral=True)
        mensajes = [m async for m in ctx.channel.history(limit=1)]
    else:
        # Coge el último mensaje anterior al comando.
        mensajes = [m async for m in ctx.channel.history(limit=1, before=ctx.message)]
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass

    if not mensajes:
        await aviso(ctx, "No hay ningun mensaje como quieres que reaccione NYA!")
        return

    objetivo = mensajes[0]
    fallidos = []

    for emoji in emojis.split():
        try:
            await objetivo.add_reaction(emoji)
        except discord.HTTPException:
            fallidos.append(emoji)

    if ctx.interaction:
        await ctx.send("✅ Hecho", ephemeral=True)

    if fallidos:
        await aviso(ctx, f"No he podido poner: {' '.join(fallidos)} ❌")


# Start the bot
bot.run(os.getenv("TOKEN"))
