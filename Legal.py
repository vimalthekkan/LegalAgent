import json
import subprocess
from serpapi import GoogleSearch
from telegram import Update
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters
)

# === Configuration ===
TELEGRAM_TOKEN = "7941796488:AAHmfMszho3JOibVwEZFQmulskt8XBa7hIA"
SERPAPI_KEY = "a33f3237ccbfaab6f49669a617ddabe7f46d26adbc776e061a51522a30ea69b2"
QUERY_RESULTS_FILE = "query_results.json"

# Global state for each user
global_user_queries = {}

# === Initialization ===
def initialize_json_file():
    try:
        with open(QUERY_RESULTS_FILE, "r") as f:
            json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        with open(QUERY_RESULTS_FILE, "w") as f:
            json.dump({}, f, indent=4)

def save_query_results(query, results):
    try:
        with open(QUERY_RESULTS_FILE, "r") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}

    data[query] = results
    with open(QUERY_RESULTS_FILE, "w") as f:
        json.dump(data, f, indent=4)

# === External API Integration ===
def perform_google_search(api_key, query):
    params = {
        "q": query,
        "hl": "en",
        "gl": "in",
        "api_key": api_key
    }
    search = GoogleSearch(params)
    results = search.get_dict()

    if "error" in results:
        raise ValueError(f"SerpAPI Error: {results['error']}")

    return {
        i: {
            "title": r.get("title", "No title available."),
            "description": r.get("snippet", "No description available."),
            "url": r.get("link", "No URL available.")
        }
        for i, r in enumerate(results.get("organic_results", []), 1)
    }

def query_llm(query, selected_results):
    query_payload = {
        "query": query,
        "results": selected_results
    }

    try:
        result = subprocess.run(
            ['ollama', 'run', 'ALIENTELLIGENCE/attorney2:latest'],
            input=json.dumps(query_payload),
            text=True,
            capture_output=True,
            encoding='utf-8'
        )

        if result.returncode == 0:
            return result.stdout.strip().replace('*', '')
        else:
            return f"LLM Error: {result.stderr.strip()}"
    except Exception as e:
        return f"Execution error: {str(e)}"

# === Telegram Bot Handlers ===
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("👋 Welcome! Send your legal research query to begin.")

async def handle_query(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    query = update.message.text.strip()
    user_data = global_user_queries.setdefault(user_id, {})

    if not query:
        await update.message.reply_text("❌ Please enter a valid query.")
        return

    if "current_query" not in user_data:
        try:
            await update.message.reply_text("🔍 Searching, please wait...")
            results = perform_google_search(SERPAPI_KEY, query)
            save_query_results(query, results)

            user_data["current_query"] = query
            user_data["results"] = results

            formatted = "\n\n".join([
                f"{i}. {res['title']}\n{res['description']}\n{res['url']}"
                for i, res in results.items()
            ])

            await update.message.reply_text(f"Here are the search results:\n\n{formatted}")
            await update.message.reply_text("📌 Reply with result numbers (comma-separated) to use them for a final answer.")
        except ValueError as e:
            await update.message.reply_text(f"Error: {e}")
    elif "selected_results" not in user_data:
        try:
            selected_indexes = [int(x.strip()) for x in query.split(",") if x.strip().isdigit()]
            selected_results = [user_data["results"].get(i) for i in selected_indexes if i in user_data["results"]]

            if not selected_results:
                await update.message.reply_text("⚠️ No valid results selected. Try again.")
                return

            await update.message.reply_text("🤖 Querying the LLM...")
            response = query_llm(user_data["current_query"], selected_results)

            user_data["selected_results"] = selected_results
            user_data["llm_response"] = response

            await update.message.reply_text(f"📘 Final Answer:\n\n{response}")
            await update.message.reply_text("✅ You can now:\n• Ask a follow-up question\n• Type 'New Query' to start over.")
        except Exception as e:
            await update.message.reply_text(f"Processing error: {e}")
    else:
        if query.lower() == "new query":
            global_user_queries[user_id] = {}
            await update.message.reply_text("🔁 Starting a new query. Please enter it.")
        else:
            await update.message.reply_text("🧠 Processing your follow-up...")
            response = query_llm(query, user_data["llm_response"])
            await update.message.reply_text(f"📘 Follow-up Answer:\n\n{response}")

# === Main Entry Point ===
def main():
    initialize_json_file()

    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_query))
    app.run_polling()

if __name__ == "__main__":
    main()
