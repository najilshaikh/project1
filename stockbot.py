import asyncio
import json
import os
import warnings
from dotenv import load_dotenv
import yfinance as yf
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, filters

warnings.filterwarnings("ignore", message=".*inplace.*")

load_dotenv(os.path.expanduser("~/projects/tradingbot/.env"))

TOKEN = os.environ['TOKEN']
OWNER_ID = int(os.environ['OWNER_ID'])# your numeric Telegram user ID
CHECK_INTERVAL = 120  # seconds
SAVE_FILE = os.path.expanduser("~/projects/tradingbot/watchlist.json")

# {"NVDA": {"target": 130.0, "alerted": False}}
watchlist = {}


def load_watchlist():
    global watchlist
    try:
        with open(SAVE_FILE) as f:
            watchlist = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        watchlist = {}


def save_watchlist():
    with open(SAVE_FILE, "w") as f:
        json.dump(watchlist, f)


async def get_price(symbol: str):
    return await asyncio.to_thread(lambda: yf.Ticker(symbol).fast_info["lastPrice"])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Stock server online.\n"
        "/price NVDA - current price\n"
        "/watch NVDA 130 - alert when price drops below alert\n"
        "/list - active alerts\n"
        "/stop NVDA - remove alert"
    )


async def price_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /price NVDA")
        return
    symbol = context.args[0].upper().strip()
    try:
        price = await get_price(symbol)
        if price is None:
            await update.message.reply_text(f"{symbol} is not a valid stock.")
        else:
            await update.message.reply_text(f"{symbol}: ${price:.2f}")
    except Exception:
        await update.message.reply_text(f"Could not fetch data for {symbol}.")
async def watch_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) < 2:
        await update.message.reply_text("Usage: /watch NVDA 150 above (or below)")
        return
    symbol = context.args[0].upper().strip()
    try:
        target = float(context.args[1])
    except ValueError:
        await update.message.reply_text("Target must be a number, e.g /watch NVDA 150 above")
        return
    direction = context.args[2].lower() if len(context.args) > 2 else "below"
    if direction not in ("above","below"):
        await update.message.reply_text("Direction must be 'above' or 'below'.")
        return
    try:
        price = await get_price(symbol)
        if price is None:
            await update.message.reply_text(f"{symbol} is not a valid stock.")
            return
    except Exception:
        await update.message.reply_text(f"Could not verify {symbol}.")
        return
    alert_id = f"{symbol}_{direction}_{target}"

    watchlist[alert_id] = {
            "symbol": symbol,
            "target": target,
            "direction": direction,
            "alerted": False
    }
    save_watchlist()
    await update.message.reply_text(
        f"Watching {symbol} (now ${price:.2f}). Alert {direction} ${target:.2f}."
    )


async def list_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not watchlist:
        await update.message.reply_text("No active alerts. Use /watch NVDA 130")
        return
    lines = [f"- {d['symbol']}: {d.get('direction','below')} ${d['target']:.2f}" for d in watchlist.values()]
    await update.message.reply_text("Active alerts:\n" + "\n".join(lines))


async def stop_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /stop NVDA")
        return

    symbol = context.args[0].upper().strip()

    removed = [
        alert_id for alert_id, data in watchlist.items()
        if data["symbol"] == symbol
    ]

    if removed:
        for alert_id in removed:
            del watchlist[alert_id]

        save_watchlist()
        await update.message.reply_text(f"Stopped all alerts for {symbol}.")
    else:
        await update.message.reply_text(f"No alerts found for {symbol}.")

async def background_check(context: ContextTypes.DEFAULT_TYPE):
    changed = False
    for alert_id, data in list(watchlist.items()):
        symbol = data["symbol"]
        try:
            price = await get_price(symbol)
            if price is None:
                continue
            if data.get("direction","below") == "below":
                triggered = price < data["target"]
            else:
                triggered = price > data["target"]
            if triggered and not data["alerted"]:
                await context.bot.send_message(
                    chat_id=OWNER_ID,
                    text=f"ALERT: {symbol} is ${price:.2f}, {data['direction']} ${data['target']:.2f}.",
                )
                data["alerted"] = True
                changed = True
            elif not triggered and data["alerted"]:
                data["alerted"] = False
                changed = True
        except Exception as e:
            print(f"Check failed for {symbol}: {e}", flush=True)
    if changed:
        save_watchlist()


def main():
    load_watchlist()
    owner = filters.User(user_id=OWNER_ID)
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start, filters=owner))
    app.add_handler(CommandHandler("price", price_cmd, filters=owner))
    app.add_handler(CommandHandler("watch", watch_cmd, filters=owner))
    app.add_handler(CommandHandler("list", list_cmd, filters=owner))
    app.add_handler(CommandHandler("stop", stop_cmd, filters=owner))
    app.job_queue.run_repeating(background_check, interval=CHECK_INTERVAL, first=10)
    app.run_polling()


if __name__ == "__main__":
    main()
