import firebase_admin
from firebase_admin import credentials, db
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters
)

# FLASK KEEP ALIVE
from flask import Flask
from threading import Thread
import asyncio
import os

# ---------------- FLASK SERVER ----------------

app_web = Flask(__name__)

@app_web.route('/')
def home():
    return "✅ Telegram Bot is running!"

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app_web.run(host="0.0.0.0", port=port)

def keep_alive():
    t = Thread(target=run_web)
    t.start()

# ---------------- CONFIG ----------------

BOT_TOKEN = "YOUR_BOT_TOKEN"
ADMIN_ID = 6651946441

# ---------------- FIREBASE ----------------

cred = credentials.Certificate("serviceAccountKey.json")

firebase_admin.initialize_app(cred, {
    "databaseURL": "https://YOUR_PROJECT_ID-default-rtdb.firebaseio.com/"
})

users_ref = db.reference("users")
channels_ref = db.reference("force_channels")
settings_ref = db.reference("settings")

admin_state = {}

# ---------------- DATABASE FUNCTIONS ----------------

def add_user(uid):
    users_ref.child(str(uid)).set(True)

def get_users():
    data = users_ref.get()
    return list(data.keys()) if data else []

def get_channels():
    data = channels_ref.get()
    return data if data else {}

def add_channel(name):
    channels_ref.push().set(name)

def delete_channel(key):
    channels_ref.child(key).delete()

def set_welcome(photo, caption):
    settings_ref.child("photo").set(photo)
    settings_ref.child("caption").set(caption)

def get_welcome():
    data = settings_ref.get()
    if data:
        return data.get("photo"), data.get("caption")
    return None, None

# ---------------- FORCE SUB CHECK ----------------

async def check_force(uid, context):

    channels = get_channels()

    for key in channels:

        ch = channels[key]

        try:
            member = await context.bot.get_chat_member(ch, uid)

            if member.status in ["left", "kicked"]:
                return False
        except:
            return False

    return True

# ---------------- ADMIN PANEL BUTTONS ----------------

def admin_panel():

    return InlineKeyboardMarkup([

        [InlineKeyboardButton("📢 Broadcast", callback_data="broadcast")],

        [InlineKeyboardButton("➕ Add Channel", callback_data="add_channel")],

        [InlineKeyboardButton("➖ Remove Channel", callback_data="remove_channel")],

        [InlineKeyboardButton("🖼 Set Welcome", callback_data="set_welcome")],

        [InlineKeyboardButton("👥 Users Count", callback_data="users")]

    ])

# ---------------- START ----------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    uid = update.effective_user.id

    add_user(uid)

    # ADMIN VIEW
    if uid == ADMIN_ID:

        await update.message.reply_text(
            "👑 Admin Panel",
            reply_markup=admin_panel()
        )
        return

    # NORMAL USER FORCE SUB

    if not await check_force(uid, context):

        buttons = []

        channels = get_channels()

        for key in channels:

            ch = channels[key]

            buttons.append([
                InlineKeyboardButton(
                    f"Join {ch}",
                    url=f"https://t.me/{ch.replace('@','')}"
                )
            ])

        await update.message.reply_text(
            "🚨 Please join all channels to use this bot",
            reply_markup=InlineKeyboardMarkup(buttons)
        )
        return

    # WELCOME MESSAGE

    photo, caption = get_welcome()

    if photo:

        await context.bot.send_photo(uid, photo, caption)

# ---------------- BUTTON HANDLER ----------------

async def button_click(update: Update, context):

    query = update.callback_query
    await query.answer()

    data = query.data

    if data == "broadcast":

        admin_state[ADMIN_ID] = "broadcast"

        await query.message.reply_text(
            "Send message/photo/video to broadcast"
        )

    elif data == "add_channel":

        admin_state[ADMIN_ID] = "add_channel"

        await query.message.reply_text(
            "Send channel username\nExample: @mychannel"
        )

    elif data == "remove_channel":

        channels = get_channels()

        buttons = []

        for key in channels:

            buttons.append([
                InlineKeyboardButton(
                    channels[key],
                    callback_data=f"delete_{key}"
                )
            ])

        await query.message.reply_text(
            "Select channel to remove",
            reply_markup=InlineKeyboardMarkup(buttons)
        )

    elif data.startswith("delete_"):

        key = data.replace("delete_", "")

        delete_channel(key)

        await query.message.reply_text("Channel removed")

    elif data == "set_welcome":

        admin_state[ADMIN_ID] = "set_welcome"

        await query.message.reply_text(
            "Send welcome image with caption"
        )

    elif data == "users":

        count = len(get_users())

        await query.message.reply_text(
            f"Total users: {count}"
        )

# ---------------- ADMIN MESSAGE HANDLER ----------------

async def admin_handler(update: Update, context):

    uid = update.effective_user.id

    if uid != ADMIN_ID:
        return

    state = admin_state.get(uid)

    # ADD CHANNEL
    if state == "add_channel":

        add_channel(update.message.text)

        await update.message.reply_text("Channel added")

        admin_state[uid] = None

    # SET WELCOME
    elif state == "set_welcome":

        if update.message.photo:

            photo = update.message.photo[-1].file_id
            caption = update.message.caption

            set_welcome(photo, caption)

            await update.message.reply_text("Welcome updated")

            admin_state[uid] = None

    # BROADCAST WITH PROGRESS
    elif state == "broadcast":

        users = get_users()

        total = len(users)
        sent = 0

        msg = await update.message.reply_text(
            "Broadcast started: 0%"
        )

        for user in users:

            try:

                if update.message.photo:

                    await context.bot.send_photo(
                        user,
                        update.message.photo[-1].file_id,
                        update.message.caption
                    )

                elif update.message.video:

                    await context.bot.send_video(
                        user,
                        update.message.video.file_id,
                        update.message.caption
                    )

                else:

                    await context.bot.send_message(
                        user,
                        update.message.text
                    )

                sent += 1

                percent = int((sent / total) * 100)

                await msg.edit_text(
                    f"Broadcast progress: {percent}%"
                )

            except:
                pass

            await asyncio.sleep(0.05)

        await msg.edit_text(
            "Broadcast completed 100%"
        )

        admin_state[uid] = None

# ---------------- MAIN ----------------

def main():

    keep_alive()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))

    app.add_handler(CallbackQueryHandler(button_click))

    app.add_handler(MessageHandler(
        filters.ALL & filters.User(ADMIN_ID),
        admin_handler
    ))

    print("✅ Bot running with Flask & Firebase")

    app.run_polling()

# ---------------- START BOT ----------------

if __name__ == "__main__":
    main()
