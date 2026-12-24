"""One-time setup: connects Phonidget to the Discord app on this PC."""
import asyncio
import sys
import webbrowser

from discord_link import DiscordError, REDIRECT, Rpc, save, sign_in

STEPS = f"""
Connect Phonidget to Discord. This takes about 3 minutes, once.

 1. Your browser opens the Discord Developer Portal. Sign in there if asked.
 2. Click "New Application", name it Phonidget, and create it.
 3. Open "OAuth2" on the left, then:
      - turn on "Public Client"
      - under Redirects, add  {REDIRECT}
      - click "Save Changes"
 4. Still on "OAuth2", copy the "Client ID" (a long number).

The Client ID is not a password. Never paste your Client Secret here: it is not needed.
"""


async def connect(client_id):
    rpc = await Rpc.connect(client_id)
    if not rpc:
        raise DiscordError("Discord is not running on this PC. Open it and run this again.")
    try:
        print("\nLook at the Discord app: it is asking for your permission. Click Authorize.")
        login = await sign_in(rpc, client_id)
        who = await rpc.ask("AUTHENTICATE", {"access_token": login["access"]})
        save(login)
        user = who.get("user") or {}
        print(f"\nDone. Connected as {user.get('global_name') or user.get('username')}.")
        print("The Discord box on your phone updates within a few seconds.")
    finally:
        rpc.close()


def main():
    print(STEPS)
    input("Press Enter to open the Developer Portal...")
    webbrowser.open("https://discord.com/developers/applications")
    client_id = input("\nPaste the Client ID here: ").strip()
    if not (client_id.isdigit() and 17 <= len(client_id) <= 20):
        sys.exit("That does not look like a Client ID. It is a number with 17 to 20 digits.")
    try:
        asyncio.run(connect(client_id))
    except (DiscordError, OSError, asyncio.TimeoutError) as e:
        sys.exit(f"\nIt did not work: {e or 'Discord did not answer'}")


if __name__ == "__main__":
    main()
