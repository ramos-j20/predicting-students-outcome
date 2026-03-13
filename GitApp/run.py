from my_app import create_app

if __name__ == '__main__':
    flask_app = create_app()
    flask_app.run(
        debug=True,         # Enables debug mode
        use_reloader=True,  # Enables auto-reload
        port=5000          # Specifies the port
    )