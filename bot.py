import io
import logging
import os
import re
from collections import OrderedDict

import discord

import llm
import media
import skills
from brain import Brain, is_insult, normalize

logging.basicConfig(level=logging.INFO)

TOKEN = os.environ["DISCORD_TOKEN"]
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
# على Railway يتحدد مسار الـ Volume تلقائياً، وبدونه تضيع الذاكرة مع كل رفع
DATA_DIR = os.getenv("RAILWAY_VOLUME_MOUNT_PATH", ".")

brain = Brain(os.path.join(DATA_DIR, "brain.db"),
              os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed.json"))

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents, allowed_mentions=discord.AllowedMentions.none())

sent: OrderedDict[int, int] = OrderedDict()  # رسالة البوت -> رقم المعلومة
asked: OrderedDict[int, str] = OrderedDict()  # رسالة البوت -> الكلام اللي رد عليه


def learn_from_owner(message, text: str, ref):
    """يتعلم من كلام المالك بدون أوامر: جمله، وكيف يرد على الناس."""
    if not text:
        return
    brain.listen(text)
    if ref and ref.author != message.author and ref.content:
        question = re.sub(rf"<@!?{client.user.id}>", "", ref.content).strip()
        if ref.author != client.user and not is_insult(question):
            brain.learn(question, text, "me")

HELP = """أنا دردوف (DRF iPen AI)، أتعلم من كلامك تلقائي. وهذي أوامر اختيارية:
`!علم الكلام = الرد` يعلمني
`!استورد` (مع ملف txt) أحفظ سطور كثيرة مرة وحدة
رد على رسالتي بـ `قل كذا` أصحح ردي
`!انس الكلام` أنساه
`!غلط` (رد على رسالتي) أشيل الرد
`!تعلم هنا` / `!لا تتعلم` أتعلم من سوالف هذا الروم
`!سولف هنا` / `!اسكت هنا` أرد على كل شي في الروم
`!امسح المتعلم` أمسح اللي تعلمته من الأعضاء
`!معلوماتي` كم أعرف"""


def channel_list(key: str) -> set[str]:
    return set(filter(None, (brain.get(key) or "").split(",")))


def toggle(key: str, channel_id: int, on: bool):
    ids = channel_list(key)
    (ids.add if on else ids.discard)(str(channel_id))
    brain.set(key, ",".join(ids))


def visible_channels(guild, member):
    # ما نكشف للعضو رومات ما يشوفها
    return [c for c in guild.channels
            if not isinstance(c, discord.CategoryChannel)
            and c.permissions_for(member).view_channel]


def room_answer(message, text: str):
    q = normalize(text)
    if not re.search(r"\b(روم|الروم|رومات|الرومات|قناه|القناه|شات)\b", q):
        return None
    channels = visible_channels(message.guild, message.author)
    if re.search(r"(وش|ايش) (ال)?رومات|كم روم", q):
        names = "\n".join(c.mention for c in channels)
        return f"هذي الرومات ({len(channels)}):\n{names}"[:1900]
    match = re.search(r"(?:وين|فين) (?:ال)?(?:روم|قناه|شات) (.+)", q)
    if match:
        wanted = match.group(1).removeprefix("ال")
        found = [c.mention for c in channels if wanted in normalize(c.name)]
        return "هذا هو: " + " ".join(found[:5]) if found else "ما فيه روم بهالاسم، دور عدل"
    if re.search(r"وش (هذا )?الروم|احنا (في )?(اي|وش) روم", q):
        return f"أنت في {message.channel.mention} يا ذكي"
    return None


async def owner_command(message, text: str) -> bool:
    cmd, _, rest = text.partition(" ")
    reply = None
    if text == "!استورد":
        file = next((f for f in message.attachments if f.filename.endswith(".txt")), None)
        if not file or file.size > 5_000_000:
            reply = "أرفق ملف txt (أقل من 5 ميقا) كل سطر فيه: `الكلام = الرد`"
        else:
            lines = (await file.read()).decode("utf-8-sig", errors="ignore").splitlines()
            reply = f"حفظت {brain.import_lines(lines)} من {len(lines)} سطر"
    elif cmd == "!علم":
        q, sep, a = rest.partition("=")
        ok = sep and brain.learn(q, a, "owner")
        reply = "أبشر، حفظتها" if ok else "اكتبها كذا: `!علم الكلام = الرد` (وبدون سب أهل أو دين)"
    elif cmd == "!انس":
        reply = "نسيتها" if brain.forget(rest) else "أصلاً ما أعرفها"
    elif cmd == "!غلط":
        ref = message.reference.message_id if message.reference else None
        if ref in sent:
            brain.forget_id(sent.pop(ref))
            reply = "حقك علي، شلتها"
        else:
            reply = "رد على الرسالة الغلط واكتب `!غلط`"
    elif text in ("!تعلم هنا", "!لا تتعلم"):
        toggle("learn", message.channel.id, text == "!تعلم هنا")
        reply = "من اليوم أتعلم من سوالف هالروم" if text == "!تعلم هنا" else "خلاص، ما أتعلم من هنا"
    elif text in ("!سولف هنا", "!اسكت هنا"):
        toggle("chat", message.channel.id, text == "!سولف هنا")
        reply = "أبشر، بسولف هنا" if text == "!سولف هنا" else "سم، بسكت إلا إذا ناديتني"
    elif text == "!امسح المتعلم":
        reply = f"مسحت {brain.forget_auto()} معلومة"
    elif text == "!معلوماتي":
        s = brain.stats()
        reply = f"أساسي: {s.get('seed', 0)} | منك: {s.get('owner', 0)} | من السوالف: {s.get('auto', 0)} | من Groq: {s.get('groq', 0)} | من كلامك: {s.get('me', 0)} رد و {brain.sentences} جملة"
    elif text == "!مساعده":
        reply = HELP
    if reply is None:
        return False
    await message.reply(reply, mention_author=False)
    return True


@client.event
async def on_ready():
    global OWNER_ID
    if not OWNER_ID:
        info = await client.application_info()
        OWNER_ID = info.team.owner_id if info.team else info.owner.id
    logging.info("البوت شغال: %s | المالك: %s", client.user, OWNER_ID)


async def think(message, said: str, is_owner: bool):
    """قول عمك والسب من المخ، بعدها اللي علمته، بعدها Groq، وإذا خلص فالمخ."""
    special = is_insult(said) or re.match(r"^(قول|قل) (عمك|عمي|عمنا)$", normalize(said))
    asked_story = re.search(r"سالفه", normalize(said)) and not llm.API_KEY
    if not special and not asked_story:
        taught = brain.taught(said)
        if taught:
            return taught
        rooms = "، ".join(c.name for c in visible_channels(message.guild, message.author))
        context = (f"اسم السيرفر: {message.guild.name}. الروم الحالي: {message.channel.name}. "
                   f"الرومات: {rooms[:1500]}")
        async with message.channel.typing():
            generated = await llm.generate(message.channel.id, message.author.display_name,
                                           said, is_owner, context)
        if generated:
            name = message.author.display_name
            # ما نحفظ رد فيه اسم شخص أو وقت، لأنه ما يصلح لغيره
            keep = name not in generated and not re.search(r"\d:\d\d", generated)
            return generated, brain.remember(said, generated) if keep else None
    return brain.reply(said, is_owner)


@client.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild:
        return
    text = re.sub(rf"<@!?{client.user.id}>", "", message.content).strip()
    is_owner = message.author.id == OWNER_ID
    if is_owner and text.startswith("!") and await owner_command(message, text):
        return
    if text.startswith("!"):
        return

    ref = message.reference.resolved if message.reference else None
    ref = ref if isinstance(ref, discord.Message) else None
    channel = str(message.channel.id)
    name_called = re.search(r"(^| )(يا )?(بوت|دردوف|drf)( |$)", normalize(text))
    called = (client.user in message.mentions
              or (ref is not None and ref.author == client.user)
              or channel in channel_list("chat")
              or name_called
              or re.match(r"^(قول|قل) (عمك|عمي|عمنا)$", normalize(text)))

    if is_owner and not (called and (ref is None or ref.author == client.user)):
        # كلامه الموجه للبوت ما ينحفظ كرد على غيره
        learn_from_owner(message, text, ref)

    # التعلم: رد عضو على المالك (دايماً) أو على عضو (في روم التعلم)
    if (not is_owner and ref and ref.content and not ref.author.bot and ref.author != message.author
            and (ref.author.id == OWNER_ID or channel in channel_list("learn"))
            and not ref.content.startswith("!")
            and not is_insult(ref.content) and not is_insult(text)):
        brain.learn(ref.content, text, "auto")
    if not called:
        return

    # ٢) التصحيح: المالك يرد على البوت ويقول "قل كذا"
    fix = re.match(r"^(?:لا )?(?:قل|قول) (?!عم)(.+)", text, re.S)
    if is_owner and fix and ref and ref.author == client.user and ref.id in asked:
        ok = brain.learn(asked[ref.id], fix[1], "owner")
        await message.reply("أبشر، المرة الجاية أقولها" if ok else "هذي ما أقدر أحفظها",
                            mention_author=False)
        return

    # ملف مرفق، أو رد على رسالة فيها ملف
    files = message.attachments or (ref.attachments if ref and ref.author != client.user else [])
    if files and not is_insult(text):
        async with message.channel.typing():
            answer = await media.read_files(files, text)
        await message.reply(answer, mention_author=False)
        return

    wanted = re.sub(r"^(يا )?(دردوف|بوت)\s+", "", text)
    if media.image_request(wanted) and not is_insult(wanted):
        async with message.channel.typing():
            image, problem = await media.make_image(message.author.id, wanted)
        if image:
            await message.reply("تفضل", mention_author=False,
                                file=discord.File(io.BytesIO(image), "dardoof.jpg"))
        else:
            await message.reply(problem, mention_author=False)
        return

    if not text:
        answer, pid = ("سم طال عمرك" if is_owner else "وش تبي"), None
    else:
        # نشيل اسمه من الكلام عشان يطابق اللي تعلمه
        said = re.sub(r"^(يا )?(دردوف|بوت|[Dd][Rr][Ff]( [Ii][Pp][Ee][Nn])?( [Aa][Ii])?)\s+", "", text)
        if is_owner:
            brain.listen(said)
        fixed = None if is_insult(said) else (room_answer(message, said) or skills.answer(said))
        if not fixed and re.search(r"(وش|ايش) (تعلمت|تعرف)|كم تعلمت", normalize(said)):
            fixed = (f"حفظت {brain.sentences} جملة من كلامك، و {brain.stats().get('me', 0)} رد. "
                     "كل ما سولفت أكثر صرت أفهم")
        answer, pid = (fixed, None) if fixed else await think(message, said, is_owner)

    msg = await message.reply(answer, mention_author=False)
    if text:
        asked[msg.id] = re.sub(r"^(يا )?(دردوف|بوت)\s+", "", text)
        if len(asked) > 500:
            asked.popitem(last=False)
    if pid is not None:
        sent[msg.id] = pid
        if len(sent) > 500:
            sent.popitem(last=False)


client.run(TOKEN)
