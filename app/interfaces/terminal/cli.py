import os
import uuid

import httpx

API_BASE = os.environ.get("CORE_AGENT_URL", "http://localhost:8000")


def _print_response(data: dict) -> None:
    if data["type"] == "message":
        print(f"assistant> {data['content']}")
    elif data["type"] == "confirmation_required":
        print(f"assistant> This action needs your approval:\n  {data['summary']}")


def _handle_confirmation(client: httpx.Client, data: dict) -> dict:
    while True:
        answer = input("Proceed? [y/n] ").strip().lower()
        if answer in ("y", "yes", "n", "no"):
            break
        print("Please answer y or n.")
    approved = answer in ("y", "yes")
    response = client.post(
        f"{API_BASE}/chat/confirm",
        json={"confirmation_id": data["confirmation_id"], "approved": approved},
    )
    response.raise_for_status()
    return response.json()


def main() -> None:
    conversation_id = str(uuid.uuid4())
    print("Personal AI OS — terminal interface. Type 'exit' to quit.")

    with httpx.Client(timeout=120.0) as client:
        while True:
            try:
                user_input = input("you> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break

            if user_input.lower() in ("exit", "quit"):
                break
            if not user_input:
                continue

            response = client.post(
                f"{API_BASE}/chat",
                json={"conversation_id": conversation_id, "message": user_input},
            )
            response.raise_for_status()
            data = response.json()

            while data["type"] == "confirmation_required":
                _print_response(data)
                data = _handle_confirmation(client, data)

            _print_response(data)


if __name__ == "__main__":
    main()
