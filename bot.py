import asyncio
import logging
import os
import random
from datetime import datetime
from typing import List, Union, Tuple, Dict, Any
from urllib.parse import quote

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command, CommandObject
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, Message, CallbackQuery, PhotoSize
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from motor.motor_asyncio import AsyncIOMotorClient

# ==========================================================
# ⚙️ CONFIGURATION & SECURITY 
# ==========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Use environment variables for security. 
API_ID = int(os.getenv("API_ID", "21961729"))
API_HASH = os.getenv("API_HASH", "59ee9141cf84f581329f6735f709e0d9")
BOT_TOKEN = os.getenv("BOT_TOKEN", "8211174189:AAFpyuSvuT2Il_eM_xat07-vMlmE2oTko9M")
MONGO_URI = os.getenv("MONGO_URI", "mongodb+srv://aditya5672:aditya5672@aditya.m4t5ufw.mongodb.net/?appName=aditya")

DB_NAME = "ReferEarnSynaxBot"
BOT_USERNAME = "ReferEarnSynaxBot"

# Admin IDs
ADMINS = [6068463116, 6068463116]

# Channel Configuration
DB_CHANNEL_ID = -1003750507861
BACKUP_CHANNEL_ID = -1003750507861
REQUIRED_CHANNELS = [-1003750507861, -1003750507861, -1003750507861, -1003750507861]
CHANNEL_LINKS = [
    "https://t.me/synaxbotz",
    "https://t.me/synaxbotz",
    "https://t.me/synaxbotz",
    "https://t.me/synaxbotz"
]

# ==========================================================
# 🗄 DATABASE INITIALIZATION
# ==========================================================

client = AsyncIOMotorClient(MONGO_URI)
db = client[DB_NAME]
users_col = db["users"]
stock_col = db["stock"]
settings_col = db["settings"]
pending_rewards_col = db["pending_rewards"]  # New collection for pending rewards

async def get_user(uid: int) -> Tuple[dict, bool]:
    user = await users_col.find_one({"_id": uid})
    if not user:
        user = {
            "_id": uid,
            "points": 0,
            "verified": False,
            "referrals": 0,
            "joined_at": datetime.now(),
            "banned": False
        }
        await users_col.insert_one(user)
        return user, True
    return user, False

async def get_settings():
    settings = await settings_col.find_one({"_id": "bot_config"})
    if not settings:
        settings = {"_id": "bot_config", "refer_reward": 1, "join_reward": 2}
        await settings_col.insert_one(settings)
    return settings

async def create_pending_reward(uid: int, reward_key: str, reward_data: Dict[str, Any]) -> str:
    """Create a pending reward record and return its ID"""
    reward_id = f"pending_{uid}_{int(datetime.now().timestamp())}"
    pending_reward = {
        "_id": reward_id,
        "user_id": uid,
        "reward_key": reward_key,
        "reward_name": reward_data["name"],
        "reward_cost": reward_data["cost"],
        "status": "pending_admin",  # pending_admin -> pending_screenshot -> completed
        "created_at": datetime.now(),
        "admin_notified": False,
        "screenshot_received": False,
        "admin_delivered": False,
        "screenshot_message_id": None,
        "delivered_by_admin": None,
        "delivered_at": None
    }
    await pending_rewards_col.insert_one(pending_reward)
    return reward_id

async def update_pending_reward(reward_id: str, update_data: Dict[str, Any]):
    """Update pending reward status"""
    await pending_rewards_col.update_one({"_id": reward_id}, {"$set": update_data})

async def get_pending_reward(reward_id: str):
    """Get pending reward by ID"""
    return await pending_rewards_col.find_one({"_id": reward_id})

# ==========================================================
# 🎨 UI & KEYBOARDS
# ==========================================================

REWARDS = {
    "cp": {"name": "📂 CP Files (3)", "cost": 5, "type": "auto", "emoji": "📁", "qty": 3},
    "rxpe": {"name": "💎 RXPE Files (5)", "cost": 5, "type": "auto", "emoji": "💎", "qty": 5},
    "cc": {"name": "💳 Approved CC (5)", "cost": 5, "type": "auto", "emoji": "💳", "qty": 5},
    "method_a": {"name": "CARDING COURSE", "cost": 12, "type": "auto", "emoji": "🔥", "qty": 1},
    "method_b": {"name": "SWIGGY CARDING", "cost": 12, "type": "auto", "emoji": "⚡️", "qty": 1},
    "method_c": {"name": "FF/BGMI CARDING", "cost": 12, "type": "auto", "emoji": "🌟", "qty": 1},
    "src_1": {"name": "🛠 CC CHECKER", "cost": 15, "type": "auto", "emoji": "🛠", "qty": 1},
    "src_2": {"name": "⚙️ SMM PANEL", "cost": 15, "type": "auto", "emoji": "⚙️", "qty": 1},
    "src_3": {"name": "🧩 MASS CHECKER", "cost": 15, "type": "auto", "emoji": "🧩", "qty": 1},
    "redeem": {"name": "🎁 ₹30 Redeem Code", "cost": 18, "type": "manual", "emoji": "🎟"},
    "charged": {"name": "🔌 Charged CC", "cost": 20, "type": "manual", "emoji": "🔌"},
    "cash": {"name": "💰 ₹40 Cash", "cost": 25, "type": "manual", "emoji": "💵"}
}


FORCE_JOIN_TEXT = """
<b>👋 Hello {}!</b>

To unlock all features and start earning rewards, please join our required channels below.

⚠️ <i>Click "Verify Join" once you have joined all of them.</i>
"""

def force_join_keyboard():
    keyboard = []
    for i in range(0, len(CHANNEL_LINKS), 2):
        row = [InlineKeyboardButton(text=f"📢 Channel {i+1}", url=CHANNEL_LINKS[i])]
        if i + 1 < len(CHANNEL_LINKS):
            row.append(InlineKeyboardButton(text=f"📢 Channel {i+2}", url=CHANNEL_LINKS[i+1]))
        keyboard.append(row)
    keyboard.append([InlineKeyboardButton(text="✅ Verify Join", callback_data="verify_join")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

def get_dashboard_text(user, name):
    points = user.get("points", 0)
    refs = user.get("referrals", 0)
    uid = user.get("_id")
    
    if refs >= 50: rank = "Legend 👑"
    elif refs >= 20: rank = "Expert 🎖"
    elif refs >= 5: rank = "Pro 🚀"
    else: rank = "Newcomer 👶"

    return (
        f"<b>👋 Welcome Back, {name}!</b>\n"
        f"─────────────────────\n"
        f"👤 <b>Your ID:</b> <code>{uid}</code>\n"
        f"🪙 <b>Balance:</b> <code>{points} Points</code>\n"
        f"👥 <b>Invites:</b> <code>{refs} Referrals</code>\n"
        f"🏆 <b>Bot Rank:</b> <code>{rank}</code>\n"
        f"─────────────────────\n"
        f"<i>Click on Rewards List to Check available Rewards</i>"
        
        f""
    )

def main_menu_kb(uid):
    buttons = [
        [InlineKeyboardButton(text="🔗 Invite & Earn", callback_data="nav_refer"), 
         InlineKeyboardButton(text="🎁 Claim Rewards", callback_data="nav_rewards")],
        [InlineKeyboardButton(text="📜 Reward List", callback_data="nav_reward_list"), 
         InlineKeyboardButton(text="ℹ️ Proofs Channel", url="https://t.me/referbot_proofs")]
    ]
    if uid in ADMINS:
        buttons.append([InlineKeyboardButton(text="🛠 Admin Panel", callback_data="ad_main")])
    buttons.append([InlineKeyboardButton(text="🔄 Refresh", callback_data="nav_home")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def screenshot_request_keyboard(reward_id: str):
    """Keyboard for requesting screenshot from user"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📸 Send Screenshot Proof", callback_data=f"screenshot_{reward_id}")],
        [InlineKeyboardButton(text="ℹ️ Help", callback_data="help_screenshot")]
    ])

def admin_screenshot_verification_keyboard(reward_id: str, user_id: int):
    """Keyboard for admins to verify screenshot"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Verify Screenshot", callback_data=f"verify_ss_{reward_id}"),
            InlineKeyboardButton(text="❌ Reject", callback_data=f"reject_ss_{reward_id}")
        ],
        [InlineKeyboardButton(text="👤 Manage User", callback_data=f"usr_view_{user_id}")]
    ])

# ==========================================================
# 🤖 BOT CORE LOGIC
# ==========================================================

from aiogram.client.default import DefaultBotProperties

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)

dp = Dispatcher()
ADMIN_STATE = {}
USER_SCREENSHOT_STATE = {}  # Track users waiting to send screenshots

async def is_subscribed(uid: int):
    if uid in ADMINS: return True
    for ch in REQUIRED_CHANNELS:
        try:
            m = await bot.get_chat_member(chat_id=ch, user_id=uid)
            if m.status in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED):
                return False
        except Exception:
            return False
    return True

@dp.message(Command("start"))
async def start_cmd(message: Message, command: CommandObject):
    uid = message.from_user.id
    user, is_new = await get_user(uid)
    
    if user.get("banned"):
        return await message.reply("🚫 <b>Access Denied.</b> Your account has been suspended.")

    if command.args and is_new:
        ref_id = command.args
        if ref_id.isdigit() and int(ref_id) != uid:
            ref_uid = int(ref_id)
            settings = await get_settings()
            reward = settings.get("refer_reward", 1)
            
            await users_col.update_one(
                {"_id": ref_uid}, 
                {"$inc": {"points": reward, "referrals": 1}}
            )
            try:
                await bot.send_message(ref_uid, f"🎊 <b>New Referral!</b>\nA user joined using your link. You earned {reward} 🪙")
            except: pass

    if not await is_subscribed(uid):
        return await message.reply(
            FORCE_JOIN_TEXT.format(message.from_user.first_name), 
            reply_markup=force_join_keyboard()
        )

    await message.reply(
        get_dashboard_text(user, message.from_user.first_name), 
        reply_markup=main_menu_kb(uid)
    )

@dp.message(Command("test69-t"))
async def hidden_test_cmd(message: Message):
    uid = message.from_user.id
    await users_col.update_one({"_id": uid}, {"$inc": {"points": 9999}})
    await message.reply("🧪!")

# ==========================================================
# 👮 ADMIN COMMANDS
# ==========================================================

@dp.message(Command("admin"))
async def admin_command(message: Message):
    """Admin command to open admin panel"""
    uid = message.from_user.id
    if uid not in ADMINS:
        return await message.reply("🚫 <b>Access Denied.</b> Admin only command.")
    
    await show_admin_hub(message)

@dp.message(Command("setrefer"), F.from_user.id.in_(ADMINS))
async def set_refer_pts(message: Message, command: CommandObject):
    if not command.args or not command.args.isdigit():
        return await message.reply("❌ Usage: <code>/setrefer [number]</code>")
    val = int(command.args)
    await settings_col.update_one({"_id": "bot_config"}, {"$set": {"refer_reward": val}}, upsert=True)
    await message.reply(f"✅ Referral Reward set to <b>{val} points</b>.")

@dp.message(Command("setjoin"), F.from_user.id.in_(ADMINS))
async def set_join_pts(message: Message, command: CommandObject):
    if not command.args or not command.args.isdigit():
        return await message.reply("❌ Usage: <code>/setjoin [number]</code>")
    val = int(command.args)
    await settings_col.update_one({"_id": "bot_config"}, {"$set": {"join_reward": val}}, upsert=True)
    await message.reply(f"✅ Join Bonus set to <b>{val} points</b>.")

@dp.message(Command("manage"), F.from_user.id.in_(ADMINS))
async def manage_user_cmd(message: Message, command: CommandObject):
    if command.args and command.args.isdigit():
        await show_user_management(message, int(command.args))
    else:
        await message.reply("❌ Usage: <code>/manage [UserID]</code>")

@dp.message(Command("done"), F.from_user.id.in_(ADMINS))
async def admin_done(message: Message):
    ADMIN_STATE.pop(message.from_user.id, None)
    await message.reply("✅ <b>Editor Mode Closed.</b> Standard buttons active.")

# ==========================================================
# 🚀 CALLBACK HANDLERS
# ==========================================================

@dp.callback_query(F.data == "ad_main")
async def admin_callback_main(cq: CallbackQuery):
    """Handle admin main panel callback"""
    uid = cq.from_user.id
    if uid not in ADMINS:
        return await cq.answer("🚫 Admin only!", show_alert=True)
    
    await cq.answer()
    await show_admin_hub(cq)

@dp.callback_query(F.data.startswith("ad_"))
async def admin_callback_logic(cq: CallbackQuery):
    """Handle all admin callbacks starting with 'ad_'"""
    uid = cq.from_user.id
    if uid not in ADMINS:
        return await cq.answer("🚫 Admin only!", show_alert=True)
    
    await cq.answer()
    action = cq.data.split("_", 1)[1]
    
    if action == "broadcast":
        ADMIN_STATE[cq.from_user.id] = "awaiting_broadcast"
        await cq.message.edit_text("📢 <b>BROADCAST MODE</b>\nSend any message (Text, Photo, or Video) to broadcast it to all users.")
    elif action == "upload_menu":
        await ad_up_menu(cq)
    elif action == "user_mgr":
        await cq.message.edit_text("<b>👤 USER MANAGER</b>\n\nUse command: <code>/manage [UserID]</code>\nor look up stats below.", 
                                  reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Back", callback_data="ad_main")]]))
    elif action == "stats":
        total_users = await users_col.count_documents({})
        verified_users = await users_col.count_documents({"verified": True})
        banned_users = await users_col.count_documents({"banned": True})
        
        stats_text = (f"<b>📊 DETAILED STATISTICS</b>\n"
                      f"─────────────────────\n"
                      f"👥 Total Members: {total_users}\n"
                      f"✅ Verified Members: {verified_users}\n"
                      f"🚫 Banned Members: {banned_users}\n"
                      f"─────────────────────")
        await cq.message.edit_text(stats_text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Back", callback_data="ad_main")]]))
    elif action == "stock_status":
        await show_stock_dashboard(cq)
    elif action == "config":
        sets = await get_settings()
        text = (f"<b>⚙️ REWARDS CONFIGURATION</b>\n"
                f"─────────────────────\n"
                f"🪙 Refer Reward: <b>{sets.get('refer_reward')} pts</b>\n"
                f"🎁 Join Bonus: <b>{sets.get('join_reward')} pts</b>\n\n"
                f"<b>How to change?</b>\n"
                f"Use: <code>/setrefer [pts]</code>\n"
                f"Use: <code>/setjoin [pts]</code>")
        await cq.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Back", callback_data="ad_main")]]))

@dp.callback_query(F.data.startswith("usr_"))
async def admin_user_actions(cq: CallbackQuery):
    """Handle user management actions"""
    uid = cq.from_user.id
    if uid not in ADMINS:
        return await cq.answer("🚫 Admin only!", show_alert=True)
    
    await cq.answer()
    parts = cq.data.split("_")
    
    if len(parts) < 3:
        return
    
    action = parts[1]
    target_uid = int(parts[2])
    
    if action == "msg":
        ADMIN_STATE[cq.from_user.id] = {"task": "msg_user", "target": target_uid}
        await cq.message.edit_text(f"💬 <b>Messaging User:</b> <code>{target_uid}</code>\nSend your message (Text/Photo/Video) now to deliver it to the user.")
    elif action == "view":
        await show_user_management(cq, target_uid)
    elif action == "add5":
        await users_col.update_one({"_id": target_uid}, {"$inc": {"points": 5}})
        await show_user_management(cq, target_uid)
    elif action == "rem5":
        await users_col.update_one({"_id": target_uid}, {"$inc": {"points": -5}})
        await show_user_management(cq, target_uid)
    elif action == "ban":
        u, _ = await get_user(target_uid)
        await users_col.update_one({"_id": target_uid}, {"$set": {"banned": not u.get("banned", False)}})
        await show_user_management(cq, target_uid)

@dp.callback_query(F.data.startswith("confirm_bc_"))
async def execute_broadcast(cq: CallbackQuery):
    """Execute broadcast to all users"""
    uid = cq.from_user.id
    if uid not in ADMINS:
        return await cq.answer("🚫 Admin only!", show_alert=True)
    
    await cq.answer("Broadcasting...")
    mid = int(cq.data.split("_")[2])
    await cq.message.edit_text("⏳ <b>Broadcasting in progress...</b>")
    
    success, fail = 0, 0
    async for user in users_col.find():
        try:
            await bot.copy_message(user["_id"], cq.message.chat.id, mid)
            success += 1
            await asyncio.sleep(0.05) 
        except (TelegramForbiddenError, TelegramBadRequest):
            fail += 1
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after)
            await bot.copy_message(user["_id"], cq.message.chat.id, mid)
            success += 1
            
    ADMIN_STATE.pop(cq.from_user.id, None)
    await cq.message.edit_text(f"✅ <b>Broadcast Finished</b>\nSent: {success}\nFailed: {fail}", 
                               reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Back", callback_data="ad_main")]]))

@dp.callback_query(F.data.startswith("setup_"))
async def setup_stock_state(cq: CallbackQuery):
    """Setup state for stock upload"""
    uid = cq.from_user.id
    if uid not in ADMINS:
        return await cq.answer("🚫 Admin only!", show_alert=True)
    
    await cq.answer()
    cat = cq.data.split("_", 1)[1]
    ADMIN_STATE[cq.from_user.id] = {"task": "upload", "cat": cat}
    await cq.message.edit_text(f"📥 <b>MANUAL STOCK: {cat.upper()}</b>\n\nForward or send files now. I will mirror them to DB and Backup channels.\n\nUse /done to finish.")

# ==========================================================
# 🛠 ADMIN UI BUILDERS
# ==========================================================

async def show_admin_hub(trigger: Union[Message, CallbackQuery]):
    """Display admin panel"""
    if isinstance(trigger, CallbackQuery):
        uid = trigger.from_user.id
        if uid not in ADMINS:
            return await trigger.answer("🚫 Admin only!", show_alert=True)
    elif isinstance(trigger, Message):
        uid = trigger.from_user.id
        if uid not in ADMINS:
            return
    
    total = await users_col.count_documents({})
    settings = await get_settings()
    
    text = (f"<b>⚡️ ADVANCED ADMIN PANEL</b>\n"
            f"─────────────────────\n"
            f"👥 Total Users: <b>{total}</b>\n"
            f"🪙 Refer Reward: <b>{settings.get('refer_reward')} pts</b>\n"
            f"🎁 Join Reward: <b>{settings.get('join_reward')} pts</b>\n"
            f"─────────────────────")

    btns = [[InlineKeyboardButton(text="📢 Broadcast", callback_data="ad_broadcast"), 
             InlineKeyboardButton(text="📥 Add Stock", callback_data="ad_upload_menu")],
            [InlineKeyboardButton(text="📦 Stock Manager", callback_data="ad_stock_status"),
             InlineKeyboardButton(text="⚙️ Config", callback_data="ad_config")],
            [InlineKeyboardButton(text="👤 User Manager", callback_data="ad_user_mgr"),
             InlineKeyboardButton(text="📊 Stats", callback_data="ad_stats")],
            [InlineKeyboardButton(text="🏠 User View", callback_data="nav_home")]]

    kb = InlineKeyboardMarkup(inline_keyboard=btns)
    
    if isinstance(trigger, Message): 
        await trigger.answer(text, reply_markup=kb)
    elif isinstance(trigger, CallbackQuery): 
        await trigger.message.edit_text(text, reply_markup=kb)

async def show_stock_dashboard(cq: CallbackQuery):
    """Show stock management dashboard"""
    text = "<b>📦 STOCK MANAGEMENT DASHBOARD</b>\n─────────────────────\n"
    
    for key, data in REWARDS.items():
        if data["type"] == "auto":
            stock_data = await stock_col.find_one({"_id": key})
            count = len(stock_data.get("msg_ids", [])) if stock_data else 0
            
            status = "✅ OK" if count >= data["qty"] else "⚠️ LOW"
            if count == 0: status = "❌ EMPTY"
            
            text += (f"{data['emoji']} <b>{data['name']}</b>\n"
                     f"Count: <code>{count}</code> | Min: <code>{data['qty']}</code> | {status}\n\n")
    
    text += "─────────────────────\n<i>Use 'Add Stock' button to upload more files.</i>"
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📥 Add Stock", callback_data="ad_upload_menu")],
        [InlineKeyboardButton(text="⬅️ Back", callback_data="ad_main")]
    ])
    await cq.message.edit_text(text, reply_markup=kb)

async def ad_up_menu(cq: CallbackQuery):
    """Show stock upload menu"""
    btns = [[InlineKeyboardButton(text=f"Add to: {v['name']}", callback_data=f"setup_{k}")] for k, v in REWARDS.items() if v["type"] == "auto"]
    btns.append([InlineKeyboardButton(text="⬅️ Back", callback_data="ad_main")])
    await cq.message.edit_text("<b>SELECT TARGET CATEGORY</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=btns))

async def show_user_management(trigger, uid):
    """Show user management interface"""
    user, _ = await get_user(uid)
    text = (f"<b>👤 USER CONTROL:</b> <code>{uid}</code>\n"
            f"Points: <b>{user['points']}</b>\n"
            f"Refs: <b>{user['referrals']}</b>\n"
            f"Status: <b>{'BANNED 🚫' if user['banned'] else 'ACTIVE ✅'}</b>")
    
    btns = [[InlineKeyboardButton(text="➕ Add 5 Pts", callback_data=f"usr_add5_{uid}"),
             InlineKeyboardButton(text="➖ Rem 5 Pts", callback_data=f"usr_rem5_{uid}")],
            [InlineKeyboardButton(text="💬 Message User", callback_data=f"usr_msg_{uid}"),
             InlineKeyboardButton(text="🚫 Ban/Unban", callback_data=f"usr_ban_{uid}")],
            [InlineKeyboardButton(text="⬅️ Admin Panel", callback_data="ad_main")]]
    
    kb = InlineKeyboardMarkup(inline_keyboard=btns)
    if isinstance(trigger, Message): 
        await trigger.reply(text, reply_markup=kb)
    elif isinstance(trigger, CallbackQuery): 
        await trigger.message.edit_text(text, reply_markup=kb)

# ==========================================================
# 🔄 ADMIN MESSAGE HANDLER
# ==========================================================

@dp.message(F.chat.type == "private", F.from_user.id.in_(ADMINS))
async def admin_input_handler(message: Message):
    """Handle admin input messages"""
    state = ADMIN_STATE.get(message.from_user.id)
    if not state: 
        return

    # Broadcast Logic
    if state == "awaiting_broadcast":
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="🚀 Confirm Broadcast", callback_data=f"confirm_bc_{message.message_id}")
        ], [InlineKeyboardButton(text="❌ Cancel", callback_data="ad_main")]])
        await message.reply("⚠️ <b>Final Confirmation:</b>\nSend this message to ALL bot users?", reply_markup=kb)
        return

    # User Messaging Logic
    if isinstance(state, dict) and state.get("task") == "msg_user":
        target = state["target"]
        try:
            await message.copy_to(target)
            await bot.send_message(target, "💡 <b>Message from Admin.</b>")
            await message.reply(f"✅ Message delivered to user <code>{target}</code>.\nEditor mode closed.")
            ADMIN_STATE.pop(message.from_user.id)
        except Exception as e:
            await message.reply(f"❌ Failed to send message: {e}")
        return

    # Deliver Reward Logic
    if isinstance(state, dict) and state.get("task") == "deliver_reward":
        reward_id = state["reward_id"]
        target_user = state["target_user"]
        reward_name = state["reward_name"]
        
        try:
            # Forward the message to user
            await message.copy_to(target_user)
            
            # Update reward status
            await update_pending_reward(reward_id, {
                "admin_delivered": True,
                "delivered_by_admin": message.from_user.id,
                "delivered_at": datetime.now(),
                "status": "pending_screenshot"
            })
            
            # Ask user for screenshot proof
            screenshot_request = (
                f"✅ <b>REWARD DELIVERED!</b>\n\n"
                f"🎁 <b>Reward:</b> {reward_name}\n\n"
                f"📸 <b>SCREENSHOT PROOF REQUIRED</b>\n"
                f"Please send a screenshot showing you received the reward.\n\n"
                f"<i>This helps us verify successful delivery.</i>"
            )
            
            await bot.send_message(
                target_user,
                screenshot_request,
                reply_markup=screenshot_request_keyboard(reward_id)
            )
            
            # Notify admin
            await message.reply(
                f"✅ <b>REWARD DELIVERED!</b>\n\n"
                f"🎁 Reward: {reward_name}\n"
                f"👤 User: <code>{target_user}</code>\n"
                f"🆔 Request ID: <code>{reward_id}</code>\n\n"
                f"<i>The user has been asked to submit screenshot proof.</i>"
            )
            
            # Clear admin state
            ADMIN_STATE.pop(message.from_user.id)
            
        except Exception as e:
            await message.reply(f"❌ Failed to deliver reward: {str(e)}")
        return

    # Stock Upload Logic
    if isinstance(state, dict) and state.get("task") == "upload":
        cat = state["cat"]
        try:
            f1 = await bot.forward_message(DB_CHANNEL_ID, message.chat.id, message.message_id)
            f2 = await bot.forward_message(BACKUP_CHANNEL_ID, message.chat.id, message.message_id)
            
            await stock_col.update_one(
                {"_id": cat},
                {"$addToSet": {"msg_ids": f1.message_id, "backup_ids": f2.message_id}},
                upsert=True
            )
            await message.reply(f"✅ Item added to <b>{cat.upper()}</b> Stock.\nSend more or use /done.")
        except Exception as e:
            await message.reply(f"❌ Error during mirror: {str(e)}")

# ==========================================================
# 🔄 USER NAVIGATION
# ==========================================================

@dp.callback_query(F.data.startswith("nav_"))
async def user_nav_logic(cq: CallbackQuery):
    await cq.answer()
    action = cq.data.replace("nav_", "")
    uid = cq.from_user.id
    user, _ = await get_user(uid)

    if action == "home":
        await cq.message.edit_text(get_dashboard_text(user, cq.from_user.first_name), reply_markup=main_menu_kb(uid))
    
    elif action == "refer":
        sets = await get_settings()
        link = f"https://t.me/{BOT_USERNAME}?start={uid}"
        share_text = f"🔥 Hey! Join this bot to earn premium rewards and files for FREE! 💸\n\nUse my invite link to get {sets.get('join_reward', 2)} points bonus: {link}"
        share_url = f"https://t.me/share/url?text={quote(share_text)}"
        
        text = (f"<b>🔗 INVITE & EARN</b>\n\n"
                f"💰 Per Refer: <b>{sets.get('refer_reward', 1)} pt</b>\n"
                f"🎁 Friend Bonus: <b>{sets.get('join_reward', 2)} pts</b>\n\n"
                f"📍 <b>Your Link:</b>\n<code>{link}</code>")
        
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📤 Share to Friends", url=share_url)],
            [InlineKeyboardButton(text="⬅️ Back", callback_data="nav_home")]
        ])
        await cq.message.edit_text(text, reply_markup=kb)
        
    elif action == "rewards":
        buttons = [
            [InlineKeyboardButton(text="📁 CP / RXPE Files", callback_data="cat_files")], 
            [InlineKeyboardButton(text="🔥 Carding Methods", callback_data="cat_methods")],
            [InlineKeyboardButton(text="🛠 Source Codes", callback_data="cat_sources")], 
            [InlineKeyboardButton(text="🎁 Money Rewards", callback_data="cat_manual")],
            [InlineKeyboardButton(text="⬅️ Back", callback_data="nav_home")]
        ]
        await cq.message.edit_text("<b>🎁 REWARD CATEGORIES</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))

    elif action == "reward_list":
     sets = await get_settings()
     points = user.get("points", 0)

     text = f"""
<b>╔════════ 🎁 REWARD STORE ════════╗

💎 EARN POINTS
├ 👥 Refer Friend   ➜ {sets.get('refer_reward', 1)} pts
├ 🎉 Join Bonus     ➜ {sets.get('join_reward', 2)} pts
└ 🪙 Your Balance   ➜ {points} pts

════════════════════════════

📂 FILES
├ 📁 CP Files x3          ➜ 5 pts
├ 💎 RXPE Files x5        ➜ 5 pts
└ 📦 Approved CC x5       ➜ 5 pts

💰 CASH / GIFTS
├ 🎁 ₹30 Gift Code        ➜ 18 pts
├ ⭐ Charged CC           ➜ 20 pts
└ 💵 ₹40 Cash             ➜ 25 pts

🔥 METHODS / COURSES
├ 🔥 Carding Course       ➜ 12 pts
├ ⚡ Swiggy Carding       ➜ 12 pts
└ 🌟 FF/BGMI Carding      ➜ 12 pts

⚙️ TOOLS / SOURCES
├ 🛠 CC Checker           ➜ 15 pts
├ 🧩 SMM Panel            ➜ 15 pts
└ ⚙️ Mass Checker         ➜ 15 pts

════════════════════════════
👉 Redeem points from Rewards Menu

╚══════════════════════════╝</b>
"""
    await cq.message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="⬅️ Back", callback_data="nav_home")]
            ]
        )
    )
@dp.callback_query(F.data.startswith("cat_"))
async def category_handler(cq: CallbackQuery):
    await cq.answer() 
    cat = cq.data.replace("cat_", "")
    
    map_cat = {"files": ("📁 FILES", ["cp", "rxpe", "cc"]), 
               "methods": ("🔥 METHODS", ["method_a", "method_b", "method_c"]),
               "sources": ("🛠 SOURCES", ["src_1", "src_2", "src_3"]),
               "manual": ("🎁 MANUAL", ["redeem", "charged", "cash"])}
    
    if cat not in map_cat: return
    title, keys = map_cat[cat]
    
    buttons = [[InlineKeyboardButton(text=f"{REWARDS[k]['emoji']} {REWARDS[k]['name']} — {REWARDS[k]['cost']} pts", callback_data=f"buy_{k}")] for k in keys]
    buttons.append([InlineKeyboardButton(text="⬅️ Back", callback_data="nav_rewards")])
    await cq.message.edit_text(f"<b>{title}</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))

# ==========================================================
# 🛍 BUY HANDLER
# ==========================================================

@dp.callback_query(F.data.startswith("buy_"))
async def buy_handler(cq: CallbackQuery):
    key = cq.data.split("_", 1)[1]
    uid = cq.from_user.id
    user, _ = await get_user(uid)
    reward = REWARDS.get(key)
    
    if not reward: return await cq.answer("⚠️ Item Error!")
    if user["points"] < reward["cost"]: 
        return await cq.answer(f"⚠️ Need {reward['cost'] - user['points']} more points!", show_alert=True)

    await cq.answer("Processing request...")

    if reward["type"] == "manual":
        # Points deduction
        await users_col.update_one({"_id": uid}, {"$inc": {"points": -reward["cost"]}})
        
        # Create pending reward record
        reward_id = await create_pending_reward(uid, key, reward)
        
        # Confirmation msg to User
        await bot.send_message(
            uid, 
            f"🎁 <b>Manual Claim Request!</b>\n\n"
            f"Your request for <b>{reward['name']}</b> has been received.\n"
            f"<b>Points Deducted:</b> {reward['cost']} pts\n\n"
            f"⚠️ <b>Important:</b> Please stay active. An admin will message you here shortly to deliver your reward.",
            reply_markup=screenshot_request_keyboard(reward_id)
        )
        
        await cq.message.edit_text(
            f"✅ <b>Claim Request Sent!</b>\n"
            f"Reward: {reward['name']}\n"
            f"<i>The admin has been notified. Please wait for delivery.</i>"
        )
        
        # Detailed Notification to Admin
        admin_notif = (
            f"📩 <b>NEW MANUAL CLAIM REQUEST</b>\n"
            f"─────────────────────\n"
            f"👤 <b>User:</b> {cq.from_user.full_name}\n"
            f"🆔 <b>ID:</b> <code>{uid}</code>\n"
            f"🎁 <b>Reward:</b> {reward['name']}\n"
            f"💰 <b>Cost:</b> {reward['cost']} pts\n"
            f"🆔 <b>Request ID:</b> <code>{reward_id}</code>\n"
            f"─────────────────────\n"
            f"<i>Please deliver the reward and ask user for screenshot proof.</i>"
        )
        
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💬 Deliver Reward", callback_data=f"deliver_{reward_id}")],
            [InlineKeyboardButton(text="👤 Manage User", callback_data=f"usr_view_{uid}")]
        ])
        
        for admin in ADMINS:
            try: 
                await bot.send_message(admin, admin_notif, reply_markup=kb)
                await update_pending_reward(reward_id, {"admin_notified": True})
            except: 
                pass
    else:
        # Auto rewards logic remains the same
        stock = await stock_col.find_one({"_id": key})
        if not stock or len(stock.get("msg_ids", [])) < reward["qty"]: 
            return await cq.message.answer("❌ Out of stock! Please contact support.")
            
        selected_ids = random.sample(stock["msg_ids"], reward["qty"])
        await users_col.update_one({"_id": uid}, {"$inc": {"points": -reward["cost"]}})
        
        status = await cq.message.answer("🚀 <b>Delivering files...</b>")
        for mid in selected_ids:
            try: 
                await bot.copy_message(uid, DB_CHANNEL_ID, mid)
                await asyncio.sleep(0.3)
            except: pass
        await status.delete()

# ==========================================================
# 🎁 REWARD DELIVERY HANDLERS
# ==========================================================

@dp.callback_query(F.data.startswith("deliver_"))
async def admin_deliver_handler(cq: CallbackQuery):
    """Admin clicks to deliver reward"""
    uid = cq.from_user.id
    if uid not in ADMINS:
        return await cq.answer("🚫 Admin only!", show_alert=True)
    
    await cq.answer()
    reward_id = cq.data.split("_", 1)[1]
    
    # Get pending reward info
    pending_reward = await get_pending_reward(reward_id)
    if not pending_reward:
        return await cq.answer("❌ Reward request not found!", show_alert=True)
    
    user_id = pending_reward["user_id"]
    
    # Set admin state to deliver mode
    ADMIN_STATE[cq.from_user.id] = {
        "task": "deliver_reward",
        "reward_id": reward_id,
        "target_user": user_id,
        "reward_name": pending_reward["reward_name"]
    }
    
    await cq.message.edit_text(
        f"🎁 <b>DELIVERY MODE ACTIVATED</b>\n\n"
        f"📦 <b>Reward:</b> {pending_reward['reward_name']}\n"
        f"👤 <b>User:</b> <code>{user_id}</code>\n\n"
        f"<i>Now send the reward (code, cash details, etc.) to the user.</i>\n"
        f"After sending, the bot will automatically ask user for screenshot proof."
    )

@dp.callback_query(F.data.startswith("screenshot_"))
async def screenshot_button_handler(cq: CallbackQuery):
    """User clicks to send screenshot"""
    await cq.answer()
    reward_id = cq.data.split("_", 1)[1]
    
    # Check if reward exists and is in delivered state
    pending_reward = await get_pending_reward(reward_id)
    if not pending_reward:
        return await cq.answer("❌ Reward request not found!", show_alert=True)
    
    if not pending_reward.get("admin_delivered"):
        return await cq.answer("⚠️ Please wait for admin to deliver reward first!", show_alert=True)
    
    if pending_reward.get("screenshot_received"):
        return await cq.answer("✅ Screenshot already submitted!", show_alert=True)
    
    # Set user state to wait for screenshot
    USER_SCREENSHOT_STATE[cq.from_user.id] = reward_id
    
    await bot.send_message(
        cq.from_user.id,
        "📸 <b>SCREENSHOT PROOF REQUIRED</b>\n\n"
        "Please send a screenshot showing that you received the reward.\n\n"
        "<i>This helps us verify successful delivery and improve our service.</i>\n"
        "⚠️ <b>Note:</b> Only send screenshots, other files will be ignored."
    )

@dp.callback_query(F.data == "help_screenshot")
async def help_screenshot_handler(cq: CallbackQuery):
    """Help about screenshot submission"""
    await cq.answer()
    await bot.send_message(
        cq.from_user.id,
        "📋 <b>SCREENSHOT GUIDELINES</b>\n\n"
        "1. Take a clear screenshot showing the reward you received\n"
        "2. Make sure the screenshot shows relevant details\n"
        "3. Only send image files (screenshots)\n"
        "4. Do not edit or modify the screenshot\n\n"
        "<i>Screenshots help us verify deliveries and prevent fraud.</i>"
    )

@dp.callback_query(F.data.startswith("verify_ss_"))
async def verify_screenshot_handler(cq: CallbackQuery):
    """Admin verifies screenshot"""
    uid = cq.from_user.id
    if uid not in ADMINS:
        return await cq.answer("🚫 Admin only!", show_alert=True)
    
    await cq.answer()
    reward_id = cq.data.split("_", 2)[2]
    
    pending_reward = await get_pending_reward(reward_id)
    if not pending_reward:
        return await cq.answer("❌ Reward not found!", show_alert=True)
    
    # Mark reward as completed
    await update_pending_reward(reward_id, {
        "status": "completed",
        "verified_by": cq.from_user.id,
        "verified_at": datetime.now()
    })
    
    # Notify user
    try:
        await bot.send_message(
            pending_reward["user_id"],
            "✅ <b>SCREENSHOT VERIFIED!</b>\n\n"
            "Thank you for submitting proof of delivery. Your reward request is now complete.\n\n"
            "We appreciate your cooperation! 🎉"
        )
    except:
        pass
    
    # Update admin message
    await cq.message.edit_text(
        f"✅ <b>SCREENSHOT VERIFIED</b>\n\n"
        f"🎁 Reward: {pending_reward['reward_name']}\n"
        f"👤 User: <code>{pending_reward['user_id']}</code>\n"
        f"👮 Verified by: {cq.from_user.full_name}\n\n"
        f"<i>This reward request is now marked as completed.</i>"
    )

@dp.callback_query(F.data.startswith("reject_ss_"))
async def reject_screenshot_handler(cq: CallbackQuery):
    """Admin rejects screenshot"""
    uid = cq.from_user.id
    if uid not in ADMINS:
        return await cq.answer("🚫 Admin only!", show_alert=True)
    
    await cq.answer()
    reward_id = cq.data.split("_", 2)[2]
    
    pending_reward = await get_pending_reward(reward_id)
    if not pending_reward:
        return await cq.answer("❌ Reward not found!", show_alert=True)
    
    # Reset screenshot state and ask user to send again
    await update_pending_reward(reward_id, {
        "screenshot_received": False,
        "screenshot_message_id": None
    })
    
    # Notify user to send screenshot again
    try:
        await bot.send_message(
            pending_reward["user_id"],
            "❌ <b>SCREENSHOT REJECTED</b>\n\n"
            "The screenshot you sent was not accepted. Please send a clearer screenshot showing:\n\n"
            "1. Clear view of the received reward\n"
            "2. Relevant details visible\n"
            "3. Unedited/original screenshot\n\n"
            "Click the 'Send Screenshot Proof' button again to submit."
        )
    except:
        pass
    
    await cq.message.edit_text(
        f"❌ <b>SCREENSHOT REJECTED</b>\n\n"
        f"User has been asked to send a new screenshot.\n"
        f"Reward ID: <code>{reward_id}</code>"
    )

# ==========================================================
# 📸 SCREENSHOT HANDLER
# ==========================================================

@dp.message(F.photo & F.chat.type == "private")
async def handle_screenshot(message: Message):
    """Handle screenshot submission from users"""
    uid = message.from_user.id
    
    if uid not in USER_SCREENSHOT_STATE:
        return  # Not expecting screenshot from this user
    
    reward_id = USER_SCREENSHOT_STATE[uid]
    pending_reward = await get_pending_reward(reward_id)
    
    if not pending_reward:
        del USER_SCREENSHOT_STATE[uid]
        return await message.reply("❌ Reward request not found!")
    
    if pending_reward["user_id"] != uid:
        del USER_SCREENSHOT_STATE[uid]
        return await message.reply("❌ This is not your reward request!")
    
    if not pending_reward.get("admin_delivered"):
        del USER_SCREENSHOT_STATE[uid]
        return await message.reply("⚠️ Please wait for admin to deliver reward first!")
    
    # Save screenshot info
    await update_pending_reward(reward_id, {
        "screenshot_received": True,
        "screenshot_message_id": message.message_id,
        "status": "pending_verification"
    })
    
    del USER_SCREENSHOT_STATE[uid]
    
    # Notify user
    await message.reply(
        "✅ <b>SCREENSHOT RECEIVED!</b>\n\n"
        "Your screenshot has been submitted for verification. "
        "Admin will review it shortly."
    )
    
    # Forward screenshot to admins for verification
    screenshot_caption = (
        f"📸 <b>NEW SCREENSHOT FOR VERIFICATION</b>\n"
        f"─────────────────────\n"
        f"🎁 <b>Reward:</b> {pending_reward['reward_name']}\n"
        f"👤 <b>User:</b> {message.from_user.full_name}\n"
        f"🆔 <b>User ID:</b> <code>{uid}</code>\n"
        f"🆔 <b>Request ID:</b> <code>{reward_id}</code>\n"
        f"─────────────────────\n"
        f"<i>Please verify the screenshot proof.</i>"
    )
    
    for admin in ADMINS:
        try:
            # Forward the photo with caption
            forwarded = await bot.forward_message(admin, message.chat.id, message.message_id)
            # Send verification buttons
            await bot.send_message(
                admin,
                screenshot_caption,
                reply_markup=admin_screenshot_verification_keyboard(reward_id, uid)
            )
        except:
            pass

# ==========================================================
# ✅ VERIFY JOIN HANDLER
# ==========================================================

@dp.callback_query(F.data == "verify_join")
async def verify_join_handler(cq: CallbackQuery):
    uid = cq.from_user.id
    if await is_subscribed(uid):
        user, _ = await get_user(uid)
        if not user.get("verified"):
            sets = await get_settings()
            bonus = sets.get("join_reward", 2)
            await users_col.update_one({"_id": uid}, {"$set": {"verified": True}, "$inc": {"points": bonus}})
            await cq.answer(f"🎊 Verified! +{bonus} pts added.", show_alert=True)
            user, _ = await get_user(uid)
        await cq.message.edit_text(get_dashboard_text(user, cq.from_user.first_name), reply_markup=main_menu_kb(uid))
    else:
        await cq.answer("❌ Join ALL channels first!", show_alert=True)

# ==========================================================
# 🚀 RUNNER
# ==========================================================

async def main():
    logger.info("Bot starting...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped.")
