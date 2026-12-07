from app import reset

# a reset asked in the previous session that could not finish (file still in use): done before the
# configuration reads private/.env
reset.apply()

from app.main import main  # noqa: E402

if __name__ == "__main__":
    main()
