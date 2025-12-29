from telegram.ext import Application, CommandHandler, MessageHandler, filters

# Token del bot
TOKEN = "8333133488:AAEA4QTFp83UGvbK-cgJfBlA8qU-c0eWWno"

# Responder a cualquier mensaje sencillo
async def echo(update, context):
    await update.message.reply_text(f"👋 Hola {update.effective_user.first_name}, escribiste: {update.message.text}")

# Comando oculto: Marianne
async def marianne(update, context):
    await update.message.reply_text("🔗 https://libro-exclusivo.onrender.com")

def main():
    app = Application.builder().token(TOKEN).build()

    # Responde a cualquier texto
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, echo))

    # Comando oculto
    app.add_handler(CommandHandler("Marianne", marianne))

    app.run_polling()

if __name__ == "__main__":
    main()
