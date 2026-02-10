import os
import json
import asyncio
from threading import Thread

import firebase_admin
from firebase_admin import credentials, db

from flask import Flask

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

# =====================================================
# FLASK KEEP ALIVE SERVER (for Render free plan)
# =====================================================

web_app = Flask(__name__)

@web_app.route("/")
def home():
    return "✅ TeamStudyHUB Bot is running!"

def run_web():
    port = int(os.environ.get("PORT", 10000))
    web_app.run(host="0.0.0.0", port=port)

def keep_alive():
    t = Thread(target=run_web)
    t.start()

# =====================================================
# LOAD ENV VARIABLES
# =====================================================

BOT_TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID"))

firebase_json = os.environ.get("FIREBASE_KEY")

if not firebase_json:
    raise Exception("FIREBASE_KEY not set in environment")

firebase_dict = json.loads(firebase_json)

# =====================================================
# FIREBASE INIT
# =====================================================

cred = credentials.Certificate(firebase_dict)

firebase_admin.initialize_app(cred, {
    "databaseURL": f"https://{firebase_dict['project_id']}-default-rtdb.firebaseio.com/"
})

users_ref = db.reference("users")
channels_ref = db.reference("force_channels")
settings_ref = db.reference("settings")

# =====================================================
# ADMIN STATE TRACKING
# =====================================================

admin_state = {}

# =====================================================
# DATABASE FUNCTIONS
# =====================================================

def add_user(user_id):
    users_ref.child(str(user_id)).set(True)

def get_users():
    data = users_ref.get()
    return list(data.keys()) if data else []

def get_channels():
    data = channels_ref.get()
    return data if data else {}

def add_channel(channel):
    channels_ref.push().set(channel)

def remove_channel(key):
    channels_ref.child(key).delete()

def set_welcome(photo, caption):
    settings_ref.child("photo").set(photo)
    settings_ref.child("caption").set(caption)

def get_welcome():
    data = settings_ref.get()
    if data:
        return data.get("photo"), data.get("caption")
    return None, None

# =====================================================
# FORCE SUB CHECK
# =====================================================

async def check_force(user_id, context):

    channels = get_channels()

    for key in channels:

        ch = channels[key]

        try:
            member = await context.bot.get_chat_member(ch, user_id)

            if member.status in ["left", "kicked"]:
                return False

        except:
            return False

    return True

# =====================================================
# ADMIN PANEL BUTTONS
# =====================================================

def admin_panel():

    return InlineKeyboardMarkup([

        [InlineKeyboardButton("📢 Broadcast", callback_data="broadcast")],

        [InlineKeyboardButton("➕ Add Channel", callback_data="add_channel")],

        [InlineKeyboardButton("➖ Remove Channel", callback_data="remove_channel")],

        [InlineKeyboardButton("🖼 Set Welcome Message", callback_data="set_welcome")],

        [InlineKeyboardButton("👥 Users Count", callback_data="users_count")]

    ])

# =====================================================
# START COMMAND
# =====================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    user_id = update.effective_user.id

    add_user(user_id)

    # ADMIN VIEW
    if user_id == ADMIN_ID:

        await update.message.reply_text(
            "👑 Admin Panel",
            reply_markup=admin_panel()
        )
        return

    # NORMAL USER FORCE SUB

    if not await check_force(user_id, context):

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

    # SHOW WELCOME MESSAGE

    photo, caption = get_welcome()

    if photo:
        await context.bot.send_photo(user_id, photo, caption)

# =====================================================
# BUTTON HANDLER
# =====================================================

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):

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
            "Select channel to remove:",
            reply_markup=InlineKeyboardMarkup(buttons)
        )

    elif data.startswith("delete_"):

        key = data.replace("delete_", "")

        remove_channel(key)

        await query.message.reply_text("Channel removed successfully")

    elif data == "set_welcome":

        admin_state[ADMIN_ID] = "set_welcome"

        await query.message.reply_text(
            "Send welcome image with caption"
        )

    elif data == "users_count":

        count = len(get_users())

        await query.message.reply_text(
            f"Total users: {count}"
        )

# =====================================================
# ADMIN MESSAGE HANDLER
# =====================================================

async def admin_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):

    user_id = update.effective_user.id

    if user_id != ADMIN_ID:
        return

    state = admin_state.get(user_id)

    # ADD CHANNEL
    if state == "add_channel":

        add_channel(update.message.text)

        await update.message.reply_text("Channel added successfully")

        admin_state[user_id] = None

    # SET WELCOME
    elif state == "set_welcome":

        if update.message.photo:

            photo = update.message.photo[-1].file_id
            caption = update.message.caption

            set_welcome(photo, caption)

            await update.message.reply_text("Welcome message updated")

            admin_state[user_id] = None

    # BROADCAST
    elif state == "broadcast":

        users = get_users()

        total = len(users)
        sent = 0

        progress_msg = await update.message.reply_text(
            "Broadcast started: 0%"
        )

        for uid in users:

            try:

                if update.message.photo:

                    await context.bot.send_photo(
                        uid,
                        update.message.photo[-1].file_id,
                        update.message.caption
                    )

                elif update.message.video:

                    await context.bot.send_video(
                        uid,
                        update.message.video.file_id,
                        update.message.caption
                    )

                else:

                    await context.bot.send_message(
                        uid,
                        update.message.text
                    )

                sent += 1

                percent = int((sent / total) * 100)

                await progress_msg.edit_text(
                    f"Broadcast progress: {percent}%"
                )

            except:
                pass

            await asyncio.sleep(0.03)

        await progress_msg.edit_text(
            "Broadcast completed 100%"
        )

        admin_state[user_id] = None

# =====================================================
# MAIN FUNCTION
# =====================================================

def main():

    keep_alive()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))

    app.add_handler(CallbackQueryHandler(button_handler))

    app.add_handler(MessageHandler(
        filters.ALL & filters.User(ADMIN_ID),
        admin_message_handler
    ))

    print("✅ Bot started successfully")

    app.run_polling()

# =====================================================

if __name__ == "__main__":
    main()
