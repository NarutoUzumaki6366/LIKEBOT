import json
import os
import requests
import signal
import sys
import asyncio
import nest_asyncio
from datetime import datetime, timedelta

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes, filters

nest_asyncio.apply()

# ================= CONFIG =================
BOT_TOKEN = "8435084012:AAF0TliL7XiZiEHERM9dinDO2vnCdlbWj2E"  # Your Bot Token
BASE_URL = "https://t.me/SPIDEYxFFLIKEBOT?start=verified"  # Your Bot's @username for start parameter
GROUP_CHAT_ID = -1002550583295  # Default group ID where the bot should function initially.

# Like API
LIKE_API_URL = "https://yaha-sabse-takatwar-me-hu.vercel.app/like"
LIKE_API_KEY = "key=FREEFIREXGOJO"  # This key is appended to the API URL.

# Shortener API
SHOTNER_API_KEY = "71da12145d6eb88ab9c9153b7eaf0df84259ac70"
SHOTNER_BASE_URL_TEMPLATE = "https://vplink.in/api?api={api_key}&url={destination_url}"

# Data Files
VERIFIED_FILE = "verified_users.json"
SHORT_LINK_FILE = "verified_links.json"
DAILY_USAGE_FILE = "daily_usage.json"
GROUP_USAGE_FILE = "group_usage.json"  # Stores [{"date": "YYYY-MM-DD", "count": X}]
ADMINS_FILE = "admins.json"
VIPS_FILE = "vips.json"
SETTINGS_FILE = "settings.json"  # Stores {"shortener_enabled": True, "command_enabled": True, "promotion_message": ""}
ALLOWED_GROUPS_FILE = "allowed_groups.json"  # Stores a list of group IDs
GROUP_LIMITS_FILE = "group_limits.json"  # Stores {"group_id_str": limit}
AUTO_LIKE_FILE = "autolike_targets.json"  # Stores [{"region": "ind", "uid": "1234567890"}]
AUTO_LIKE_LOG_FILE = "autolike_log.json"  # Stores {"date": "DD MMM YYYY, HH:MM AM/PM", "log": []}
# Limits
MAX_GROUP_LIKES = 99999999  # Default global limit for all groups
DEFAULT_USER_LIKES_PER_DAY = 1  # Number of free likes for non-VIPs after verification

# Default Admins (your user IDs)
DEFAULT_ADMINS = [6710024903]
# ==========================================

# ---------- Helper Functions for JSON persistence ----------
def load_json(path, default_data=None):
    if not os.path.exists(path):
        save_json(path, default_data)
        return default_data
    with open(path, "r") as f:
        try:
            data = json.load(f)
            # Ensure it's the expected type, otherwise return default
            if default_data is not None:
                if isinstance(default_data, list) and not isinstance(data, list):
                    print(f"Warning: {path} corrupted, returning default list.")
                    save_json(path, default_data)
                    return default_data
                if isinstance(default_data, dict) and not isinstance(data, dict):
                    print(f"Warning: {path} corrupted, returning default dict.")
                    save_json(path, default_data)
                    return default_data
            return data
        except json.JSONDecodeError:
            print(f"Warning: {path} corrupted, returning default data.")
            save_json(path, default_data)
            return default_data
        except Exception as e:
            print(f"Error loading {path}: {e}, returning default data.")
            save_json(path, default_data)
            return default_data

def save_json(path, data):
    with open(path, "w") as f:
        json.dump(data, f, indent=4)

# ---------- Bot State Management ----------
def load_settings():
    return load_json(SETTINGS_FILE, {"shortener_enabled": True, "command_enabled": True, "promotion_message": ""})

def save_settings(settings):
    save_json(SETTINGS_FILE, settings)

def load_admins():
    admins = load_json(ADMINS_FILE, DEFAULT_ADMINS)
    # Ensure default admins are always present
    for default_admin in DEFAULT_ADMINS:
        if default_admin not in admins:
            admins.append(default_admin)
    save_admins(admins)  # Save after ensuring defaults
    return admins

def save_admins(admins):
    save_json(ADMINS_FILE, admins)

def is_admin(user_id):
    return user_id in load_admins()

def load_vips():
    return load_json(VIPS_FILE, [])

def save_vips(vips):
    save_json(VIPS_FILE, vips)

def is_vip(user_id):
    return user_id in load_vips()

def load_verified_users():
    return load_json(VERIFIED_FILE, [])

def save_verified_user(user_id):
    users = load_verified_users()
    now = datetime.now().isoformat()
    found = False
    for u in users:
        if u["id"] == user_id:
            u["timestamp"] = now
            found = True
            break
    if not found:
        users.append({"id": user_id, "timestamp": now})
    save_json(VERIFIED_FILE, users)

def is_user_verified_recently(user_id):
    users = load_verified_users()
    for u in users:
        if u["id"] == user_id:
            ts = datetime.fromisoformat(u["timestamp"])
            # Verification is valid for 12 hours
            return datetime.now() - ts < timedelta(hours=12)
    return False

def load_short_links():
    return load_json(SHORT_LINK_FILE, [])

def save_short_link(user_id, param):
    data = load_short_links()
    now = datetime.now().isoformat()
    found = False
    for entry in data:
        if entry["id"] == user_id:
            entry["timestamp"] = now
            entry["param"] = param
            found = True
            break
    if not found:
        data.append({"id": user_id, "timestamp": now, "param": param})
    save_json(SHORT_LINK_FILE, data)

def is_short_link_expired(user_id):
    data = load_short_links()
    for entry in data:
        if entry["id"] == user_id:
            ts = datetime.fromisoformat(entry["timestamp"])
            # Short link is valid for 10 minutes
            return datetime.now() - ts > timedelta(minutes=10)
    return True  # If no link is found for the user, consider it expired

def load_daily_usage():
    return load_json(DAILY_USAGE_FILE, [])

def save_daily_usage(user_id):
    usage = load_daily_usage()
    today = datetime.now().strftime("%Y-%m-%d")
    found = False
    for u in usage:
        if u["id"] == user_id:
            if u["date"] == today:
                u["count"] += 1
            else:  # New day, reset count
                u["date"] = today
                u["count"] = 1
            found = True
            break
    if not found:
        usage.append({"id": user_id, "date": today, "count": 1})
    save_json(DAILY_USAGE_FILE, usage)

def get_user_daily_usage_count(user_id):
    usage = load_daily_usage()
    today = datetime.now().strftime("%Y-%m-%d")
    for u in usage:
        if u["id"] == user_id and u["date"] == today:
            return u.get("count", 0)
    return 0

def has_used_today(user_id):
    return get_user_daily_usage_count(user_id) >= DEFAULT_USER_LIKES_PER_DAY

def load_group_usage():
    """
    Group usage is stored as a list with one dictionary:
    [{"date": "YYYY-MM-DD", "count": X}]
    """
    data = load_json(GROUP_USAGE_FILE, [{"date": "1970-01-01", "count": 0}])

    current_time = datetime.now()
    reset_threshold_hour = 4  # 4 AM IST

    # Logical reset day: before 4 AM = yesterday
    logical_day_for_reset = current_time.date()
    if current_time.hour < reset_threshold_hour:
        logical_day_for_reset -= timedelta(days=1)

    # Last recorded date
    last_recorded_date_str = data[0].get("date", "1970-01-01")
    try:
        last_recorded_date = datetime.strptime(last_recorded_date_str, "%Y-%m-%d").date()
    except ValueError:
        last_recorded_date = datetime.strptime("1970-01-01", "%Y-%m-%d").date()

    # Reset condition
    if logical_day_for_reset > last_recorded_date or last_recorded_date > current_time.date():
        data = [{"date": current_time.strftime("%Y-%m-%d"), "count": 0}]
        save_json(GROUP_USAGE_FILE, data)

    return data

def save_group_usage(count):
    today = datetime.now().strftime("%Y-%m-%d")
    save_json(GROUP_USAGE_FILE, [{"date": today, "count": count}])

def increment_group_usage():
    data = load_group_usage()
    current_count = data[0]["count"] if data else 0
    new_count = current_count + 1
    save_group_usage(new_count)
    return new_count

def get_current_group_likes_used():
    data = load_group_usage()
    return data[0]["count"] if data else 0

# ---------------- Allowed Groups ----------------
def load_allowed_groups():
    return load_json(ALLOWED_GROUPS_FILE, [GROUP_CHAT_ID])

def save_allowed_groups(groups):
    save_json(ALLOWED_GROUPS_FILE, groups)

# ---------------- Group Limits ----------------
def load_group_limits():
    return load_json(GROUP_LIMITS_FILE, {})  # {"group_id_str": limit}

def save_group_limits(limits):
    save_json(GROUP_LIMITS_FILE, limits)

def get_group_limit(group_id):
    limits = load_group_limits()
    return limits.get(str(group_id), MAX_GROUP_LIKES)

# ---------------- Auto Like Functions ----------------
def load_autolike_targets():
    return load_json(AUTO_LIKE_FILE, [])

def save_autolike_targets(targets):
    save_json(AUTO_LIKE_FILE, targets)

def load_autolike_log():
    if not os.path.exists(AUTO_LIKE_LOG_FILE):
        return None
    try:
        with open(AUTO_LIKE_LOG_FILE, "r") as f:
            return json.load(f)
    except json.JSONDecodeError:
        return {"date": datetime.now().strftime("%d %b %Y, %I:%M %p"), "log": []}

def save_autolike_log(log_data):
    data = {
        "date": datetime.now().strftime("%d %b %Y, %I:%M %p"),  # Human readable
        "log": log_data
    }
    save_json(AUTO_LIKE_LOG_FILE, data)

# ---------------- API Call ----------------
async def call_like_api(region, uid):
    try:
        url = f"{LIKE_API_URL}?uid={uid}&server_name={region}&{LIKE_API_KEY}"
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        return {"error": f"API request failed: {e}"}
    except json.JSONDecodeError:
        return {"error": f"Invalid JSON response from API. Response text: {response.text}" if 'response' in locals() else "Invalid JSON response."}
    except Exception as e:
        return {"error": f"An unexpected error occurred: {e}"}

# ---------- General Bot Helpers -----------
async def get_user_name(context: ContextTypes.DEFAULT_TYPE, user_id: int):
    try:
        user = await context.bot.get_chat(user_id)
        return user.full_name or f"User {user_id}"
    except Exception:
        return f"User {user_id}"

def is_group_chat(update: Update):
    return update.message.chat.type in ["group", "supergroup"]

def check_command_enabled(func):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        settings = load_settings()
        # Allow /on to be used even if commands are generally disabled
        if not settings.get("command_enabled", True) and update.message.text.lower() != "/on":
            await update.message.reply_text("🚫 Commands are currently disabled due to maintenance. Please try again later.", parse_mode="HTML")
            return
        return await func(update, context)
    return wrapper

# ----------- Bot Commands -----------
@check_command_enabled
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_id = user.id
    name = user.first_name or "there"
    args = context.args

    if args and args[0].startswith("verified"):
        data = load_short_links()
        found_link = None
        for entry in data:
            if entry["id"] == user_id:
                found_link = entry
                break
        
        if found_link:
            time_diff = datetime.now() - datetime.fromisoformat(found_link["timestamp"])

            # bypass if under 3 minutes
            if time_diff < timedelta(minutes=3):
                await update.message.reply_text("❌ Maderchod Bypass kyu kar raha hai? Normal use kar harami. Fir se jaake verify kar.", parse_mode="HTML")
                return

            # expire after 10 minutes
            if time_diff > timedelta(minutes=10):
                await update.message.reply_text("❌ Verification failed or expired.", parse_mode="HTML")
                return
            # The param from the start link is everything after "verified"
            full_param = args[0][len("verified"):] 
            
            # Fix: Check if the stored param matches the received param
            # The stored param is just "region-uid" but the received param is "verifiedregion-uid"
            # So we need to compare just the "region-uid" part
            stored_param = found_link.get("param", "")
            received_param_without_verified = full_param
            
            if stored_param != received_param_without_verified:
                await update.message.reply_text("❌ Verification failed: Link parameter mismatch.", parse_mode="HTML")
                return
            
            save_verified_user(user_id)
            text = f"✅ Your verification is complete, <b>{name}</b>!\nYou can now use the bot."
            keyboard = InlineKeyboardMarkup(
                [[InlineKeyboardButton("👉 Use Bot Now", url="https://t.me/GOJOxLIKE")]]  # Changed to bot's @username
            )
            await update.message.reply_text(text, reply_markup=keyboard, parse_mode="HTML")
            
            # Announce verification in the group chat (if configured and valid)
            allowed_groups = load_allowed_groups()
            if GROUP_CHAT_ID and GROUP_CHAT_ID in allowed_groups:
                try:
                    await context.bot.send_message(
                        chat_id=GROUP_CHAT_ID, text=f"✅ Verified: {name} (ID: <code>{user_id}</code>)", parse_mode="HTML"
                    )
                except Exception as e:
                    print(f"Failed to send verification message to group {GROUP_CHAT_ID}: {e}")
            return
            
        await update.message.reply_text("❌ Verification failed or expired (no matching link found).", parse_mode="HTML")
    else:  # Default greeting for /start without verification parameters
        text = (
            f"👋 Hello, {name}!\n\n"
            f"I'm your Free Fire Likes Bot. Use <code>/like &lt;region&gt; &lt;uid&gt;</code> to send likes.\n\n"
            f"Type <code>/help</code> to see all commands."
        )
        await update.message.reply_text(text, parse_mode="HTML")


@check_command_enabled
async def like_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name or "there"
    
    # Only allow in allowed groups
    allowed_groups = load_allowed_groups()
    if not is_group_chat(update) or update.effective_chat.id not in allowed_groups:
        await update.message.reply_text("❌ This command can only be used in an allowed group. Please add me to a group and use /allow.", parse_mode="HTML")
        return

    loading_msg = await update.message.reply_text("⏳ Checking verification and limits...", parse_mode="HTML")

    if not context.args or len(context.args) < 2:
        await loading_msg.edit_text("❌ Please use:\n<code>/like ind 1561796267</code>\n\n(Example: ind for India server)", parse_mode="HTML")
        return

    region = context.args[0].lower()
    uid = context.args[1]

    settings = load_settings()
    shortener_enabled = settings.get("shortener_enabled", True)

    # --- VIP / Shortener Disabled Bypass ---
    if is_vip(user_id) or not shortener_enabled:
        if has_used_today(user_id) and not is_vip(user_id):  # Non-VIPs still have individual limits
            await loading_msg.edit_text(
                "🚫 You have already used your free Like today.\nCome back tomorrow after 4 AM IST.", parse_mode="HTML"
            )
            return
        
        # Check group limits for all users (VIPs also count towards group limit)
        group_id = update.effective_chat.id
        current_group_likes = get_current_group_likes_used()
        group_limit = get_group_limit(group_id)
        if current_group_likes >= group_limit:
            await loading_msg.edit_text(
                f"❌ Group daily like limit reached! (<code>{current_group_likes}/{group_limit}</code>)\n"
                f"Try again tomorrow after 4 AM IST.", parse_mode="HTML"
            )
            return

        api_response = await call_like_api(region, uid)

        if "error" in api_response:
            await loading_msg.edit_text(f"❌ Error", parse_mode="HTML")
            return

        if not is_vip(user_id):  # Only save usage for non-VIPs
            save_daily_usage(user_id)

        status = api_response.get("status")
        response_data = api_response.get("response", api_response)  # ✅ Fix: use root if no response key

        text = ""
        if status == 1:
            increment_group_usage()  # Increment for both VIP and non-VIP after successful like
            remaining_group_likes = get_group_limit(group_id) - get_current_group_likes_used()
            text = (
                f"✅ <b>Like Sent Successfully!</b>\n\n"
                f"👤 <b>Player:</b> <code>{response_data.get('PlayerNickname', 'N/A')}</code>\n"
                f"🆔 <b>UID:</b> <code>{response_data.get('UID', uid)}</code>\n"
                f"🤡 <b>Before:</b> <code>{response_data.get('LikesbeforeCommand', 0)}</code>\n"
                f"🗿 <b>After:</b> <code>{response_data.get('LikesafterCommand', 0)}</code>\n"
                f"🎉 <b>Likes Given:</b> <code>{response_data.get('LikesGivenByAPI', 0)}</code>\n"
                f"📅 <b>Key Expires:</b> <code>{response_data.get('KeyExpiresAt', 'N/A')}</code>\n"
                f"🔑 <b>Remaining API Req:</b> <code>{response_data.get('KeyRemainingRequests', 'N/A')}</code>"
            )
        elif status == 2:
            remaining_group_likes = get_group_limit(group_id) - get_current_group_likes_used()
            text = (
                f"🚫 <b>Like Limit Reached for this UID!</b>\n\n"
                f"👤 <b>Player:</b> <code>{response_data.get('PlayerNickname', 'N/A')}</code>\n"
                f"🆔 <b>UID:</b> <code>{response_data.get('UID', uid)}</code>\n"
                f"🎉 <b>Current Likes:</b> <code>{response_data.get('LikesafterCommand', 0)}</code>\n"
                f"📅 <b>Key Expires:</b> <code>{response_data.get('KeyExpiresAt', 'N/A')}</code>\n"
                f"🔑 <b>Remaining API Req:</b> <code>{response_data.get('KeyRemainingRequests', 'N/A')}</code>"
            )
        else:
            text = f"⚠️ Unexpected response from API</code>"

        promotion_message = settings.get("promotion_message", "")
        if promotion_message:
            text += f"\n\n📢 {promotion_message}"

        try:
            user_photos = await context.bot.get_user_profile_photos(user_id, limit=1)
            if user_photos.total_count > 0:
                photo_file = await user_photos.photos[0][-1].get_file()
                await context.bot.send_photo(
                    chat_id=update.effective_chat.id,
                    photo=photo_file.file_id,
                    caption=text,
                    reply_to_message_id=update.message.message_id,
                    parse_mode="HTML"
                )
                await loading_msg.delete()
            else:
                await loading_msg.edit_text(text, parse_mode="HTML")
        except Exception as e:
            print(f"Error sending photo or message: {e}")
            await loading_msg.edit_text(text, parse_mode="HTML")
        return

    # --- Shortener Verification Logic for non-VIPs when shortener_enabled ---
    if not is_user_verified_recently(user_id):
        if not is_short_link_expired(user_id):
            await loading_msg.edit_text(
                "⚠️ You must use your previous verification link first. "
                "You can generate a new one after 10 minutes from the last attempt.",
                parse_mode="HTML",
            )
            return

        user_param = f"{region}-{uid}"  # Just store region-uid without "verified" prefix
        destination_url = f"{BASE_URL}{user_param}"

        try:
            short_api = SHOTNER_BASE_URL_TEMPLATE.format(api_key=SHOTNER_API_KEY, destination_url=destination_url)
            response = requests.get(short_api).json()
            if response.get("status") != "success":
                raise Exception(response.get("message", "Unknown error during short link generation."))
            short_link = response["shortenedUrl"]
            save_short_link(user_id, user_param)  # Save only the region-uid part for comparison later
        except Exception as e:
            await loading_msg.edit_text(f"⚠️ Link generation failed:\n<code>{e}</code>", parse_mode="HTML")
            return

        text = (
            f"🔒 <b>Verification Required</b>\n\n"
            f"👤 <b>Name:</b> <code>{user_name}</code>\n"
            f"🆔 <b>UID:</b> <code>{uid}</code>\n"
            f"🌍 <b>Region:</b> <code>{region.upper()}</code>\n\n"
            f"Click the link below to verify and get your likes:\n🔗 {short_link}\n"
            f"⚠️ Link expires in 10 minutes. Complete verification in your private chat with the bot."
        )
        keyboard = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("✅ Verify & Send Likes", url=short_link)],
                [InlineKeyboardButton("❓ How to Verify?", url="https://t.me/THEGOJOAPI/115")],  # Replace with a real help link
            ]
        )
        await loading_msg.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
        return

    # --- After Verification Logic ---
    if has_used_today(user_id):
        await loading_msg.edit_text(
            "🚫 You have already used your free Like today.\nCome back tomorrow after 4 AM IST.", parse_mode="HTML"
        )
        return

    # Check group limits
    group_id = update.effective_chat.id
    current_group_likes = get_current_group_likes_used()
    group_limit = get_group_limit(group_id)
    if current_group_likes >= group_limit:
        await loading_msg.edit_text(
            f"❌ Group daily like limit reached! (<code>{current_group_likes}/{group_limit}</code>)\n"
            f"Try again tomorrow after 4 AM IST.", parse_mode="HTML"
        )
        return

    api_response = await call_like_api(region, uid)

    if "error" in api_response:
        await loading_msg.edit_text(f"❌ Error", parse_mode="HTML")
        return

    save_daily_usage(user_id)  # Save usage only after successful API call

    status = api_response.get("status")
    response_data = api_response.get("response", api_response)  # ✅ Fix: use root if no response key

    text = ""
    if status == 1:
        increment_group_usage()
        remaining_group_likes = get_group_limit(group_id) - get_current_group_likes_used()
        text = (
            f"✅ <b>Like Sent Successfully!</b>\n\n"
            f"👤 <b>Player:</b> <code>{response_data.get('PlayerNickname', 'N/A')}</code>\n"
            f"🆔 <b>UID:</b> <code>{response_data.get('UID', uid)}</code>\n"
            f"🤡 <b>Before:</b> <code>{response_data.get('LikesbeforeCommand', 0)}</code>\n"
            f"🗿 <b>After:</b> <code>{response_data.get('LikesafterCommand', 0)}</code>\n"
            f"🎉 <b>Likes Given:</b> <code>{response_data.get('LikesGivenByAPI', 0)}</code>\n"
            f"📅 <b>Key Expires:</b> <code>{response_data.get('KeyExpiresAt', 'N/A')}</code>\n"
            f"🔑 <b>Remaining API Req:</b> <code>{response_data.get('KeyRemainingRequests', 'N/A')}</code>"
        )
    elif status == 2:
        remaining_group_likes = get_group_limit(group_id) - get_current_group_likes_used()
        text = (
            f"🚫 <b>Like Limit Reached for this UID!</b>\n\n"
            f"👤 <b>Player:</b> <code>{response_data.get('PlayerNickname', 'N/A')}</code>\n"
            f"🆔 <b>UID:</b> <code>{response_data.get('UID', uid)}</code>\n"
            f"🎉 <b>Current Likes:</b> <code>{response_data.get('LikesafterCommand', 0)}</code>\n"
            f"📅 <b>Key Expires:</b> <code>{response_data.get('KeyExpiresAt', 'N/A')}</code>\n"
            f"🔑 <b>Remaining API Req:</b> <code>{response_data.get('KeyRemainingRequests', 'N/A')}</code>"
        )
    else:
        text = f"⚠️ Unexpected response from API</code>"

    promotion_message = settings.get("promotion_message", "")
    if promotion_message:
        text += f"\n\n📢 {promotion_message}"

    try:
        user_photos = await context.bot.get_user_profile_photos(user_id, limit=1)
        if user_photos.total_count > 0:
            photo_file = await user_photos.photos[0][-1].get_file()
            await context.bot.send_photo(
                chat_id=update.effective_chat.id,
                photo=photo_file.file_id,
                caption=text,
                reply_to_message_id=update.message.message_id,
                parse_mode="HTML"
            )
            await loading_msg.delete()
        else:
            await loading_msg.edit_text(text, parse_mode="HTML")
    except Exception as e:
        print(f"Error sending photo or message: {e}")
        await loading_msg.edit_text(text, parse_mode="HTML")


@check_command_enabled
async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = """
📘 HELP MENU

🔹 Core Commands:
<code>/like &lt;region&gt; &lt;uid&gt;</code> - Send likes (e.g., <code>/like ind 1234567890</code>)
<code>/check</code> - Your daily like usage status
<code>/groupstatus</code> - Current group usage stats
<code>/hey</code> - Fun command

🔹 Auto Like Commands (Admin Only):
<code>/auto &lt;region&gt; &lt;uid&gt;</code> - Add UID to daily auto-like list
<code>/removeauto &lt;region&gt; &lt;uid&gt;</code> - Remove UID from auto-like list
<code>/autolist</code> - Show all auto-like targets
<code>/autolog</code> - Show latest auto-like execution log

🔹 Admin Tools:
<code>/allow [group_id]</code> - Allow bot in a group (use in group or provide ID)
<code>/remove [group_id]</code> - Remove bot from allowed list
<code>/setremain &lt;number&gt;</code> - Set daily like limit for current group
<code>/groupreset</code> - Reset all groups' daily usage
<code>/linkon</code> - Enable shortener verification
<code>/linkoff</code> - Disable shortener verification
<code>/setvip &lt;user_id&gt;</code> or reply - Add user to VIP list
<code>/removevip &lt;user_id&gt;</code> or reply - Remove user from VIP list
<code>/viplist</code> - Show VIP users
<code>/addadmin &lt;user_id&gt;</code> or reply - Add user as bot admin
<code>/removeadmin &lt;user_id&gt;</code> or reply - Remove user as bot admin
<code>/adminlist</code> - Show bot admins
<code>/broadcast &lt;message&gt;</code> - Send message to all users and groups
<code>/send &lt;message&gt;</code> - Send message to VIPs & allowed groups
<code>/setpromotion &lt;text&gt;</code> - Set promotion message to append to <code>/like</code> response
<code>/userinfo &lt;user_id&gt;</code> or reply - Get user details
<code>/stats</code> - Bot usage statistics
<code>/status</code> - Bot system status
<code>/backup</code> - Get a backup of bot data
<code>/restore</code> - Restore bot data from a file
<code>/maintenance</code> - Toggle bot commands (maintenance mode)
<code>/on</code> - Enable all bot commands
<code>/off</code> - Disable all bot commands

🗿 Owner: @ZAXYGOJO
"""
    await update.message.reply_text(help_text, parse_mode="HTML")

@check_command_enabled
async def hey_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("I know you'r Gay (Chakka)🤡")

# Auto Like Commands
@check_command_enabled
async def auto_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Add a UID to the autolike list."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Admin only command.")
        return

    if len(context.args) != 2:
        await update.message.reply_text("⚠️ Usage: /auto <region> <uid>")
        return

    region, uid = context.args
    targets = load_autolike_targets()

    if any(t['uid'] == uid and t['region'] == region for t in targets):
        await update.message.reply_text("⚠️ This UID is already in the autolike list.")
        return

    targets.append({"region": region, "uid": uid})
    save_autolike_targets(targets)
    await update.message.reply_text(f"✅ Added UID `{uid}` ({region.upper()}) to autolike list.", parse_mode="Markdown")

@check_command_enabled
async def removeauto_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Remove a UID from the autolike list."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Admin only command.")
        return

    if len(context.args) != 2:
        await update.message.reply_text("⚠️ Usage: /removeauto <region> <uid>")
        return

    region, uid = context.args
    targets = load_autolike_targets()
    new_targets = [t for t in targets if not (t['uid'] == uid and t['region'] == region)]

    if len(new_targets) == len(targets):
        await update.message.reply_text("⚠️ UID not found in autolike list.")
        return

    save_autolike_targets(new_targets)
    await update.message.reply_text(f"✅ Removed UID `{uid}` ({region.upper()}) from autolike list.", parse_mode="Markdown")

@check_command_enabled
async def autolist_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show all autolike targets."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Admin only command.")
        return

    targets = load_autolike_targets()
    if not targets:
        await update.message.reply_text("📭 No UIDs in autolike list.")
        return

    target_list = "🎯 <b>Auto Like Targets:</b>\n\n"
    for i, target in enumerate(targets, 1):
        target_list += f"{i}. 🌍 <b>{target['region'].upper()}</b> | 🆔 <code>{target['uid']}</code>\n"

    await update.message.reply_text(target_list, parse_mode="HTML")

@check_command_enabled
async def autolog_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show the latest autolike log."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Admin only command.")
        return

    log_data = load_autolike_log()
    if not log_data:
        await update.message.reply_text("📭 No autolike log found.")
        return

    date_str = log_data.get("date", "Unknown Date")
    log_entries = log_data.get("log", [])

    if not log_entries:
        await update.message.reply_text(f"📅 {date_str}\n\n📭 No autolike activity recorded.")
        return

    # ✅ Format logs
    formatted_log = f"📅 {date_str}\n\n"
    for entry in log_entries:
        status = entry.get("Status", "Unknown")

        if status == "Success":
            formatted_log += (
                f"✅ Success\n"
                f"👤 Name: {entry.get('PlayerNickname', 'Unknown')}\n"
                f"🆔 UID: {entry.get('UID', 'N/A')}\n"
                f"🌍 Region: {entry.get('Region', 'N/A')}\n"
                f"🎉 Likes Given: {entry.get('LikesGivenByAPI', 'N/A')}\n"
                f"💎 Remains: {entry.get('RemainsLeft', 'N/A')}\n"
                f"{'-'*25}\n"
            )
        elif status == "Error":
            formatted_log += (
                f"❌ Error\n"
                f"🆔 UID: {entry.get('UID', 'N/A')}\n"
                f"🌍 Region: {entry.get('Region', 'N/A')}\n"
                f"⚠️ Message: {entry.get('Message', 'Unknown error')}\n"
                f"{'-'*25}\n"
            )
        else:
            formatted_log += f"ℹ️ Unknown entry: {entry}\n{'-'*25}\n"

    await update.message.reply_text(formatted_log)

# Admin commands for shortener (Link On/Off)
async def linkoff_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("❌ You are not authorized to use this command.")
        return
    
    settings = load_settings()
    settings["shortener_enabled"] = False
    save_settings(settings)
    await update.message.reply_text("✅ Shortener verification has been disabled. Users can directly send likes.", parse_mode="HTML")

async def linkon_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("❌ You are not authorized to use this command.")
        return
    
    settings = load_settings()
    settings["shortener_enabled"] = True
    save_settings(settings)
    await update.message.reply_text("✅ Shortener verification has been enabled.", parse_mode="HTML")

# Admin commands for VIP management
async def setvip_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("❌ You are not authorized to use this command.")
        return

    target_user_id = None
    if update.message.reply_to_message:
        target_user_id = update.message.reply_to_message.from_user.id
    elif context.args and context.args[0].isdigit():
        target_user_id = int(context.args[0])

    if not target_user_id:
        await update.message.reply_text("⚠️ Usage: Reply to a user with <code>/setvip</code> OR use <code>/setvip &lt;user_id&gt;</code>", parse_mode="HTML")
        return
    
    vips = load_vips()
    if target_user_id not in vips:
        vips.append(target_user_id)
        save_vips(vips)
        name = await get_user_name(context, target_user_id)
        await update.message.reply_text(f"✅ User {name} (ID: <code>{target_user_id}</code>) has been added to VIP list.", parse_mode="HTML")
    else:
        name = await get_user_name(context, target_user_id)
        await update.message.reply_text(f"ℹ️ User {name} (ID: <code>{target_user_id}</code>) is already in VIP list.", parse_mode="HTML")

async def removevip_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("❌ You are not authorized to use this command.")
        return

    target_user_id = None
    if update.message.reply_to_message:
        target_user_id = update.message.reply_to_message.from_user.id
    elif context.args and context.args[0].isdigit():
        target_user_id = int(context.args[0])

    if not target_user_id:
        await update.message.reply_text("⚠️ Usage: Reply to a user with <code>/removevip</code> OR use <code>/removevip &lt;user_id&gt;</code>", parse_mode="HTML")
        return
    
    vips = load_vips()
    if target_user_id in vips:
        vips.remove(target_user_id)
        save_vips(vips)
        name = await get_user_name(context, target_user_id)
        await update.message.reply_text(f"✅ User {name} (ID: <code>{target_user_id}</code>) has been removed from VIP list.", parse_mode="HTML")
    else:
        name = await get_user_name(context, target_user_id)
        await update.message.reply_text(f"ℹ️ User {name} (ID: <code>{target_user_id}</code>) is not in VIP list.", parse_mode="HTML")

async def viplist_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("❌ You are not authorized to use this command.")
        return
    
    vips = load_vips()
    if not vips:
        await update.message.reply_text("❌ No VIP users found.")
        return
    
    vip_list_names = []
    for vip_id in vips:
        name = await get_user_name(context, vip_id)
        vip_list_names.append(f"👑 {name} (ID: <code>{vip_id}</code>)")
    
    await update.message.reply_text("🌟 <b>VIP Users:</b>\n" + "\n".join(vip_list_names), parse_mode="HTML")

# Admin commands for bot admin management
async def addadmin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("❌ You are not authorized to use this command.")
        return
    
    target_admin_id = None
    if update.message.reply_to_message:
        target_admin_id = update.message.reply_to_message.from_user.id
    elif context.args and context.args[0].isdigit():
        target_admin_id = int(context.args[0])

    if not target_admin_id:
        await update.message.reply_text("⚠️ Usage: Reply to a user with <code>/addadmin</code> OR use <code>/addadmin &lt;user_id&gt;</code>", parse_mode="HTML")
        return

    admins = load_admins()
    if target_admin_id not in admins:
        admins.append(target_admin_id)
        save_admins(admins)
        name = await get_user_name(context, target_admin_id)
        await update.message.reply_text(f"✅ User {name} (ID: <code>{target_admin_id}</code>) has been added as an admin.", parse_mode="HTML")
    else:
        name = await get_user_name(context, target_admin_id)
        await update.message.reply_text(f"ℹ️ User {name} (ID: <code>{target_admin_id}</code>) is already an admin.", parse_mode="HTML")

async def removeadmin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("❌ You are not authorized to use this command.")
        return
    
    target_admin_id = None
    if update.message.reply_to_message:
        target_admin_id = update.message.reply_to_message.from_user.id
    elif context.args and context.args[0].isdigit():
        target_admin_id = int(context.args[0])

    if not target_admin_id:
        await update.message.reply_text("⚠️ Usage: Reply to a user with <code>/removeadmin</code> OR use <code>/removeadmin &lt;user_id&gt;</code>", parse_mode="HTML")
        return

    admins = load_admins()
    if target_admin_id in admins:
        if target_admin_id in DEFAULT_ADMINS:
            await update.message.reply_text(f"❌ User <code>{target_admin_id}</code> is a default admin and cannot be removed.", parse_mode="HTML")
            return
        admins.remove(target_admin_id)
        save_admins(admins)
        name = await get_user_name(context, target_admin_id)
        await update.message.reply_text(f"✅ User {name} (ID: <code>{target_admin_id}</code>) has been removed from admins.", parse_mode="HTML")
    else:
        name = await get_user_name(context, target_admin_id)
        await update.message.reply_text(f"ℹ️ User {name} (ID: <code>{target_admin_id}</code>) is not an admin.", parse_mode="HTML")

async def adminlist_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("❌ You are not authorized to use this command.")
        return

    admins = load_admins()
    if not admins:
        await update.message.reply_text("❌ No admins found.")
        return
    
    admin_list_names = []
    for admin_id in admins:
        name = await get_user_name(context, admin_id)
        admin_list_names.append(f"🛡️ {name} (ID: <code>{admin_id}</code>)")
    
    await update.message.reply_text("🔐 <b>Admins:</b>\n" + "\n".join(admin_list_names), parse_mode="HTML")

# General bot status and management
@check_command_enabled
async def check_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name or "Dear User"
    
    is_user_vip = is_vip(user_id)
    user_likes_today = get_user_daily_usage_count(user_id)

    status_text = ""
    if is_user_vip:
        status_text = "UNLIMITED (👑 VIP)"
    else:
        status_text = f"<code>{user_likes_today}/{DEFAULT_USER_LIKES_PER_DAY}</code> {'✅ Used' if user_likes_today >= DEFAULT_USER_LIKES_PER_DAY else '❌ Not Used'}"

    await update.message.reply_text(
        f"👤 <b>{user_name}</b>, YOUR STATUS:\n\n"
        f"🎯 <b>Free Request:</b> {status_text}\n"
        f"🗿 <b>Owner:</b> @ZAXYGOJO",
        parse_mode="HTML"
    )

@check_command_enabled
async def groupstatus_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_group_chat(update):
        await update.message.reply_text("❌ This command can only be used in a group.")
        return

    group_id = update.effective_chat.id
    allowed_groups = load_allowed_groups()
    if group_id not in allowed_groups:
        await update.message.reply_text("❌ This group is not allowed to use the bot. Ask an admin to /allow it.")
        return

    current_usage = get_current_group_likes_used()
    group_limit = get_group_limit(group_id)

    await update.message.reply_text(
        f"📊 <b>Group Usage Status</b>\n\n"
        f"🆔 <b>Group ID:</b> <code>{group_id}</code>\n"
        f"✅ <b>Likes used today:</b> <code>{current_usage}/{group_limit}</code>\n"
        f"⏰ <b>Reset Time:</b> 4 AM IST daily",
        parse_mode="HTML"
    )

@check_command_enabled
async def remain_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    daily_usage = load_daily_usage()
    today = datetime.now().strftime("%Y-%m-%d")
    
    used_users_today = 0
    for entry in daily_usage:
        if entry.get("date") == today and entry.get("count", 0) > 0:
            used_users_today += 1

    await update.message.reply_text(
        f"📊 <b>Today's Individual User Usage</b>\n\n"
        f"✅ <b>Users who sent likes today:</b> <code>{used_users_today}</code>\n"
        f"📅 <b>Date:</b> <code>{today}</code>",
        parse_mode="HTML"
    )

@check_command_enabled
async def allow_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Unauthorized command usage.")
        return

    target_group_id = None
    if is_group_chat(update) and not context.args:
        target_group_id = update.effective_chat.id
    elif context.args and context.args[0].lstrip('-').isdigit():  # Allows negative IDs
        target_group_id = int(context.args[0])

    if not target_group_id:
        await update.message.reply_text("⚠️ Usage: Use <code>/allow</code> in the target group OR <code>/allow &lt;group_id&gt;</code>", parse_mode="HTML")
        return

    allowed_groups = load_allowed_groups()
    if target_group_id not in allowed_groups:
        allowed_groups.append(target_group_id)
        save_allowed_groups(allowed_groups)
        await update.message.reply_text(f"✅ Group <code>{target_group_id}</code> added to allowed list.", parse_mode="HTML")
    else:
        await update.message.reply_text(f"ℹ️ Group <code>{target_group_id}</code> is already in the allowed list.", parse_mode="HTML")

@check_command_enabled
async def remove_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Unauthorized command usage.")
        return

    target_group_id = None
    if is_group_chat(update) and not context.args:
        target_group_id = update.effective_chat.id
    elif context.args and context.args[0].lstrip('-').isdigit():
        target_group_id = int(context.args[0])

    if not target_group_id:
        await update.message.reply_text("⚠️ Usage: Use <code>/remove</code> in the target group OR <code>/remove &lt;group_id&gt;</code>", parse_mode="HTML")
        return
            
    allowed_groups = load_allowed_groups()
    if target_group_id in allowed_groups:
        allowed_groups.remove(target_group_id)
        save_allowed_groups(allowed_groups)
        await update.message.reply_text(f"❌ Group <code>{target_group_id}</code> removed from allowed list.", parse_mode="HTML")
    else:
        await update.message.reply_text(f"ℹ️ Group <code>{target_group_id}</code> is not in the allowed list.", parse_mode="HTML")

@check_command_enabled
async def groupreset_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Unauthorized command usage.")
        return

    # Reset global group usage
    save_group_usage(0)
    await update.message.reply_text("✅ All groups' daily like usage has been reset to 0.", parse_mode="HTML")

@check_command_enabled
async def setremain_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Unauthorized command usage.")
        return

    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text("⚠️ Usage: <code>/setremain &lt;number&gt;</code> (Sets daily limit for current group)", parse_mode="HTML")
        return

    if not is_group_chat(update):
        await update.message.reply_text("⚠️ This command must be used in a group to set its specific limit.", parse_mode="HTML")
        return

    group_id = str(update.effective_chat.id)  # Store as string key
    new_limit = int(context.args[0])
    
    group_limits = load_group_limits()
    group_limits[group_id] = new_limit
    save_group_limits(group_limits)
    await update.message.reply_text(f"✅ Daily like limit for this group set to <code>{new_limit}</code> likes.", parse_mode="HTML")

@check_command_enabled
async def broadcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Unauthorized")
        return

    if not context.args:
        await update.message.reply_text("⚠️ Usage: <code>/broadcast &lt;message&gt;</code>", parse_mode="HTML")
        return

    text = " ".join(context.args)
    sent_to_users = 0
    sent_to_groups = 0
    failed_users = 0
    failed_groups = 0
    
    msg = await update.message.reply_text("📢 Broadcasting started...", parse_mode="HTML")

    # Get unique user IDs from all data files
    all_user_ids = set()
    for entry in load_daily_usage():
        all_user_ids.add(entry["id"])
    for entry in load_verified_users():
        all_user_ids.add(entry["id"])
    for entry in load_short_links():  # Also include users who tried to verify
        all_user_ids.add(entry["id"])
    all_user_ids.update(load_vips())
    all_user_ids.update(load_admins())

    # Send to all known users
    for uid in list(all_user_ids):
        try:
            await context.bot.send_message(uid, text, parse_mode="HTML")
            sent_to_users += 1
        except Exception:
            failed_users += 1
        await asyncio.sleep(0.1)  # Small delay to avoid hitting Telegram API limits

    # Send to all allowed groups
    for gid in load_allowed_groups():
        try:
            await context.bot.send_message(gid, text, parse_mode="HTML")
            sent_to_groups += 1
        except Exception:
            failed_groups += 1
        await asyncio.sleep(0.1)

    await msg.edit_text(f"📢 <b>Broadcast Complete!</b>\n\n"
                        f"✅ Sent to {sent_to_users} users (Failed: {failed_users})\n"
                        f"✅ Sent to {sent_to_groups} groups (Failed: {failed_groups})", parse_mode="HTML")

@check_command_enabled
async def send_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_vip(user_id) and not is_admin(user_id):  # Only VIPs and Admins can use this
        await update.message.reply_text("⛔ Unauthorized")
        return

    text = " ".join(context.args)
    if not text:
        await update.message.reply_text("⚠️ Please provide a message to send.", parse_mode="HTML")
        return

    success_users = []
    success_groups = []
    failed_users = []
    failed_groups = []

    # Send to VIP users
    vips = load_vips()
    for vip_id in vips:
        try:
            user = await context.bot.get_chat(vip_id)
            username = f"@{user.username}" if user.username else user.full_name
            await context.bot.send_message(vip_id, text, parse_mode="HTML")
            success_users.append(f"{username} (ID: <code>{vip_id}</code>)")
        except Exception as e:
            failed_users.append(f"User <code>{vip_id}</code>")
            print(f"Error sending to VIP user {vip_id}: {e}")
        await asyncio.sleep(0.1)

    # Send to allowed groups
    allowed_groups = load_allowed_groups()
    for group_id in allowed_groups:
        try:
            chat = await context.bot.get_chat(group_id)
            group_name = chat.title or f"Group {group_id}"
            await context.bot.send_message(group_id, text, parse_mode="HTML")
            success_groups.append(f"{group_name} (ID: <code>{group_id}</code>)")
        except Exception as e:
            failed_groups.append(f"Group <code>{group_id}</code>")
            print(f"Error sending to group {group_id}: {e}")
        await asyncio.sleep(0.1)

    response = "📢 <b>Message Delivery Report</b>\n\n"
    if success_users:
        response += f"✅ <b>Sent to {len(success_users)} VIP users:</b>\n" + "\n".join(success_users) + "\n\n"
    if success_groups:
        response += f"✅ <b>Sent to {len(success_groups)} allowed groups:</b>\n" + "\n".join(success_groups) + "\n\n"
    if failed_users:
        response += f"❌ <b>Failed to send to {len(failed_users)} VIP users:</b>\n" + "\n".join(failed_users) + "\n\n"
    if failed_groups:
        response += f"❌ <b>Failed to send to {len(failed_groups)} groups:</b>\n" + "\n".join(failed_groups)

    await update.message.reply_text(response[:4096], parse_mode="HTML")

@check_command_enabled
async def setpromotion_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_vip(user_id) and not is_admin(user_id):  # Only VIPs and Admins can use this
        await update.message.reply_text("⛔ Unauthorized")
        return

    settings = load_settings()
    settings["promotion_message"] = " ".join(context.args)
    save_settings(settings)
    await update.message.reply_text("✅ Promotion message set and will be appended to '<code>/like</code>' command responses.", parse_mode="HTML")

@check_command_enabled
async def userinfo_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Unauthorized")
        return

    target_user_id = None
    if update.message.reply_to_message:
        target_user_id = update.message.reply_to_message.from_user.id
    elif context.args and context.args[0].isdigit():
        target_user_id = int(context.args[0])

    if not target_user_id:
        await update.message.reply_text("⚠️ Usage: Reply to a user with <code>/userinfo</code> OR use <code>/userinfo &lt;user_id&gt;</code>", parse_mode="HTML")
        return

    try:
        user = await context.bot.get_chat(target_user_id)
        is_vip_status = "✅" if is_vip(target_user_id) else "❌"
        is_admin_status = "✅" if is_admin(target_user_id) else "❌"
        
        daily_usage_count = get_user_daily_usage_count(target_user_id)
        
        last_used_date = "Never"
        for entry in load_daily_usage():
            if entry["id"] == target_user_id:
                last_used_date = entry["date"]
                break

        await update.message.reply_text(
            f"👤 <b>User Information</b>\n\n"
            f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
            f"📛 <b>Name:</b> {user.full_name}\n"
            f"🔗 <b>Username:</b> @{user.username if user.username else 'N/A'}\n"
            f"👑 <b>VIP:</b> {is_vip_status}\n"
            f"🛡️ <b>Admin:</b> {is_admin_status}\n"
            f"📅 <b>Last Like Used:</b> {last_used_date}\n"
            f"📈 <b>Likes Today:</b> <code>{daily_usage_count}/{DEFAULT_USER_LIKES_PER_DAY}</code>",
            parse_mode="HTML"
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Error: <code>{str(e)}</code>", parse_mode="HTML")

@check_command_enabled
async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Unauthorized")
        return

    settings = load_settings()
    shortener_status = "✅ Enabled" if settings.get("shortener_enabled", True) else "❌ Disabled"
    commands_status = "✅ Enabled" if settings.get("command_enabled", True) else "❌ Disabled (Maintenance)"

    total_unique_users = set()
    for entry in load_daily_usage():
        total_unique_users.add(entry["id"])
    for entry in load_verified_users():
        total_unique_users.add(entry["id"])
    for entry in load_short_links():
        total_unique_users.add(entry["id"])
    
    today = datetime.now().strftime("%Y-%m-%d")
    active_users_today = 0
    for entry in load_daily_usage():
        if entry.get("date") == today and entry.get("count", 0) > 0:
            active_users_today += 1

    group_usage_data = load_group_usage()
    group_likes_today = group_usage_data[0]["count"] if group_usage_data else 0
    group_limits_data = load_group_limits()
    
    # Auto like stats
    autolike_targets = load_autolike_targets()
    
    await update.message.reply_text(
        f"📊 <b>Bot Status</b>\n\n"
        f"👥 <b>Total Unique Users Ever:</b> <code>{len(total_unique_users)}</code>\n"
        f"📅 <b>Users Sent Likes Today:</b> <code>{active_users_today}</code>\n"
        f"👑 <b>VIP Users:</b> <code>{len(load_vips())}</code>\n"
        f"🛡️ <b>Admins:</b> <code>{len(load_admins())}</code>\n"
        f"💬 <b>Allowed Groups:</b> <code>{len(load_allowed_groups())}</code>\n"
        f"🎯 <b>Auto Like Targets:</b> <code>{len(autolike_targets)}</code>\n"
        f"🔗 <b>Shortener:</b> {shortener_status}\n"
        f"⚙️ <b>Commands:</b> {commands_status}\n"
        f"📈 <b>Group Likes Today:</b> <code>{group_likes_today}/{MAX_GROUP_LIKES}</code> (Default)\n"
        f"Custom Group Limits Set: <code>{len(group_limits_data)}</code>",
        parse_mode="HTML"
    )

@check_command_enabled
async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Unauthorized")
        return

    daily_usage_data = load_daily_usage()
    
    daily_user_counts = {}
    for entry in daily_usage_data:
        date = entry.get("date")
        if date:
            daily_user_counts[date] = daily_user_counts.get(date, 0) + 1

    today = datetime.now().strftime("%Y-%m-%d")
    week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    
    users_today = daily_user_counts.get(today, 0)
    users_last_7_days = sum(count for date, count in daily_user_counts.items() if date >= week_ago)
    total_users_who_used_likes = len({entry["id"] for entry in daily_usage_data})

    await update.message.reply_text(
        f"📈 <b>Usage Statistics</b>\n\n"
        f"📅 <b>Users who sent likes today:</b> <code>{users_today}</code>\n"
        f"🗓️ <b>Users who sent likes last 7 days:</b> <code>{users_last_7_days}</code>\n"
        f"📊 <b>Total unique users who ever sent likes:</b> <code>{total_users_who_used_likes}</code>\n"
        f"👑 <b>VIP Users:</b> <code>{len(load_vips())}</code>\n"
        f"💬 <b>Allowed Groups:</b> <code>{len(load_allowed_groups())}</code>\n"
        f"🎯 <b>Auto Like Targets:</b> <code>{len(load_autolike_targets())}</code>",
        parse_mode="HTML"
    )

@check_command_enabled
async def backup_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Unauthorized")
        return

    backup_data = {
        "verified_users": load_verified_users(),
        "verified_links": load_short_links(),
        "daily_usage": load_daily_usage(),
        "group_usage": load_group_usage(),
        "admins": load_admins(),
        "vips": load_vips(),
        "settings": load_settings(),
        "allowed_groups": load_allowed_groups(),
        "group_limits": load_group_limits(),
        "autolike_targets": load_autolike_targets(),
    }

    backup_filename = f"bot_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(backup_filename, "w") as f:
        json.dump(backup_data, f, indent=4)

    await context.bot.send_document(
        chat_id=update.effective_chat.id,
        document=open(backup_filename, "rb"),
        filename=backup_filename,
        caption="✅ Bot data backup created successfully."
    )
    os.remove(backup_filename)  # Clean up local backup file

@check_command_enabled
async def restore_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Unauthorized")
        return

    if not update.message.document:
        await update.message.reply_text("⚠️ Please send a backup JSON file to restore from.", parse_mode="HTML")
        return

    download_path = "restore_backup_temp.json"
    file = await context.bot.get_file(update.message.document.file_id)
    await file.download_to_drive(download_path)

    try:
        with open(download_path, "r") as f:
            backup_data = json.load(f)
        
        save_json(VERIFIED_FILE, backup_data.get("verified_users", []))
        save_json(SHORT_LINK_FILE, backup_data.get("verified_links", []))
        save_json(DAILY_USAGE_FILE, backup_data.get("daily_usage", []))
        save_json(GROUP_USAGE_FILE, backup_data.get("group_usage", [{"date": "1970-01-01", "count": 0}]))
        
        # Admins and VIPs need to be loaded and then re-saved to ensure defaults/consistency
        current_admins = load_admins()
        new_admins = list(set(backup_data.get("admins", [])) | set(DEFAULT_ADMINS))  # Merge with defaults
        save_admins(new_admins)

        save_vips(backup_data.get("vips", []))
        save_settings(backup_data.get("settings", {"shortener_enabled": True, "command_enabled": True, "promotion_message": ""}))
        save_allowed_groups(backup_data.get("allowed_groups", [GROUP_CHAT_ID]))
        save_group_limits(backup_data.get("group_limits", {}))
        save_autolike_targets(backup_data.get("autolike_targets", []))
        
        await update.message.reply_text("✅ Bot data restored successfully! Default admins are preserved.", parse_mode="HTML")
    except Exception as e:
        await update.message.reply_text(f"❌ Restore failed: <code>{str(e)}</code>", parse_mode="HTML")
    finally:
        if os.path.exists(download_path):
            os.remove(download_path)

@check_command_enabled
async def maintenance_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ Unauthorized")
        return

    settings = load_settings()
    settings["command_enabled"] = not settings.get("command_enabled", True)
    save_settings(settings)
    status = "ON 🔧" if settings["command_enabled"] else "OFF 🛑"
    await update.message.reply_text(f"🛠️ Maintenance mode: {status}\nAll bot commands are now {status}.", parse_mode="HTML")

async def on_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ You are not authorized to use this command.")
        return
        
    settings = load_settings()
    settings["command_enabled"] = True
    save_settings(settings)
    await update.message.reply_text("✅ All bot commands are now enabled.", parse_mode="HTML")

@check_command_enabled
async def off_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ You are not authorized to use this command.")
        return
        
    settings = load_settings()
    settings["command_enabled"] = False
    save_settings(settings)
    await update.message.reply_text("⛔ All bot commands are now disabled due to maintenance.", parse_mode="HTML")

@check_command_enabled
async def feedback_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("⚠️ Usage: <code>/feedback &lt;your message&gt;</code>", parse_mode="HTML")
        return

    feedback_text = " ".join(context.args)
    user = update.effective_user
    feedback_msg = (
        f"📢 <b>New Feedback Received!</b>\n\n"
        f"👤 <b>From:</b> {user.full_name}\n"
        f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
        f"🔗 <b>Username:</b> @{user.username if user.username else 'N/A'}\n"
        f"📝 <b>Message:</b> {feedback_text}"
    )

    # Send to all admins
    admins = load_admins()
    sent_count = 0
    for admin_id in admins:
        try:
            await context.bot.send_message(admin_id, feedback_msg, parse_mode="HTML")
            sent_count += 1
        except Exception as e:
            print(f"Failed to send feedback to admin {admin_id}: {e}")
            continue

    if sent_count > 0:
        await update.message.reply_text("✅ Thank you for your feedback! It has been sent to the bot admins.", parse_mode="HTML")
    else:
        await update.message.reply_text("❌ Failed to send feedback. No admins received the message.", parse_mode="HTML")

# ========= AUTO LIKE TASK =========
async def run_daily_autolike():
    """Run autolike for all saved UIDs and overwrite log file with today's results."""
    targets = load_autolike_targets()
    if not targets:
        return

    daily_log = []
    for entry in targets:
        region = entry['region']
        uid = entry['uid']
        try:
            api_response = await call_like_api(region, uid)

            # Check if API returned an error
            if "error" in api_response:
                daily_log.append({
                    "UID": uid,
                    "Region": region.upper(),
                    "Status": "Error",
                    "Message": api_response.get("error", "Unknown error")
                })
            else:
                status = api_response.get("status")
                response_data = api_response.get("response", api_response)  # ✅ Fix: use root if no response key
                
                if status == 1:
                    # Success case
                    daily_log.append({
                        "UID": uid,
                        "Region": region.upper(),
                        "Status": "Success",
                        "PlayerNickname": response_data.get('PlayerNickname', 'Unknown'),
                        "LikesGivenByAPI": response_data.get('LikesGivenByAPI', 0),
                        "RemainsLeft": response_data.get('KeyRemainingRequests', 'N/A')
                    })
                elif status == 2:
                    # Like limit reached for this UID
                    daily_log.append({
                        "UID": uid,
                        "Region": region.upper(),
                        "Status": "Success",
                        "PlayerNickname": response_data.get('PlayerNickname', 'Unknown'),
                        "LikesGivenByAPI": 0,
                        "RemainsLeft": response_data.get('KeyRemainingRequests', 'N/A'),
                        "Message": "Like limit reached for this UID"
                    })
                else:
                    daily_log.append({
                        "UID": uid,
                        "Region": region.upper(),
                        "Status": "Error",
                        "Message": f"Unexpected API status: {status}"
                    })

        except Exception as e:
            daily_log.append({
                "UID": uid,
                "Region": region.upper(),
                "Status": "Error",
                "Message": str(e)
            })

    # Save latest log (overwrite)
    save_autolike_log(daily_log)
    print(f"✅ Auto-like executed at {datetime.now().strftime('%H:%M %Y-%m-%d')}. Processed {len(targets)} targets.")

async def daily_autolike_task():
    """Background task to run auto-like daily at 4:40 AM."""
    while True:
        now = datetime.now()
        # Schedule for 4:40 AM
        target_time = now.replace(hour=4, minute=40, second=0, microsecond=0)
        
        # If current time is past 4:40 AM, schedule for 4:40 AM tomorrow
        if now >= target_time:
            target_time += timedelta(days=1)
        
        wait_seconds = (target_time - now).total_seconds()
        print(f"Scheduling auto-like for {target_time} (in {wait_seconds:.0f} seconds)")
        await asyncio.sleep(wait_seconds)
        
        # When it's time, run auto-like
        await run_daily_autolike()
        # Wait 1 minute after execution before looping for next day
        await asyncio.sleep(60)

# ----------- Background Task for Group Usage Reset -----------
async def reset_group_usage_task():
    while True:
        now = datetime.now()
        # Define reset time for 4 AM IST
        reset_time = now.replace(hour=4, minute=0, second=0, microsecond=0)
        
        # If current time is past 4 AM, schedule for 4 AM tomorrow
        if now >= reset_time:
            reset_time += timedelta(days=1)
        
        wait_seconds = (reset_time - now).total_seconds()
        print(f"Scheduling group usage reset for {reset_time} (in {wait_seconds:.0f} seconds)")
        await asyncio.sleep(wait_seconds)
        
        # When it's time, force a reset of group usage
        save_group_usage(0) 
        print(f"✅ Group like limits reset at {datetime.now().strftime('%H:%M %Y-%m-%d')}.")
        # Small delay to prevent immediate re-trigger if execution is too fast
        await asyncio.sleep(60)  # Wait 1 minute after reset before looping for next day

# ----------- Shutdown Handling -----------
def handle_shutdown(signum, frame):
    print("🚫 Bot stopping gracefully...")
    # Any specific cleanup for temporary files can go here if needed
    sys.exit(0)

signal.signal(signal.SIGINT, handle_shutdown)  # Ctrl+C
signal.signal(signal.SIGTERM, handle_shutdown)  # kill command

# ----------- Main Bot Setup -----------
if __name__ == "__main__":
    # Ensure initial files exist with default values on startup
    load_admins() 
    load_vips()
    load_settings()
    load_verified_users()
    load_short_links()
    load_daily_usage()
    load_group_usage()  # Ensure initial group usage state is correct after 4 AM logic
    load_allowed_groups()
    load_group_limits()
    load_autolike_targets()
    
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    
    # Core Commands
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("like", like_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("hey", hey_command))

    # User Status Commands
    app.add_handler(CommandHandler("check", check_command))
    app.add_handler(CommandHandler("groupstatus", groupstatus_command))
    app.add_handler(CommandHandler("remain", remain_command))
    app.add_handler(CommandHandler("feedback", feedback_command))

    # Auto Like Commands
    app.add_handler(CommandHandler("auto", auto_command))
    app.add_handler(CommandHandler("removeauto", removeauto_command))
    app.add_handler(CommandHandler("autolist", autolist_command))
    app.add_handler(CommandHandler("autolog", autolog_command))

    # Admin/VIP Commands
    app.add_handler(CommandHandler("linkoff", linkoff_command))
    app.add_handler(CommandHandler("linkon", linkon_command))
    app.add_handler(CommandHandler("setvip", setvip_command))
    app.add_handler(CommandHandler("removevip", removevip_command))
    app.add_handler(CommandHandler("viplist", viplist_command))
    app.add_handler(CommandHandler("addadmin", addadmin_command))
    app.add_handler(CommandHandler("removeadmin", removeadmin_command))
    app.add_handler(CommandHandler("adminlist", adminlist_command))
    app.add_handler(CommandHandler("allow", allow_command))
    app.add_handler(CommandHandler("remove", remove_command))
    app.add_handler(CommandHandler("setremain", setremain_command))
    app.add_handler(CommandHandler("groupreset", groupreset_command))
    app.add_handler(CommandHandler("setpromotion", setpromotion_command))
    app.add_handler(CommandHandler("broadcast", broadcast_command))
    app.add_handler(CommandHandler("send", send_command))
    app.add_handler(CommandHandler("userinfo", userinfo_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("backup", backup_command))
    app.add_handler(CommandHandler("restore", restore_command))
    app.add_handler(CommandHandler("maintenance", maintenance_command))
    app.add_handler(CommandHandler("on", on_command))  # This one bypasses check_command_enabled
    app.add_handler(CommandHandler("off", off_command))

    print("🤖 Nilay Likes Bot is running...")
    
    # Start the asynchronous tasks
    loop = asyncio.get_event_loop()
    loop.create_task(reset_group_usage_task())
    loop.create_task(daily_autolike_task())
    
    # Run the bot
    app.run_polling(drop_pending_updates=True)  # drop_pending_updates prevents processing old messages
    
    #NOTHING IS MORE IMPORTANT THAN ZAXYGOJO😂🗿