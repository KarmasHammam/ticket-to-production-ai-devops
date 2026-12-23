"""Run two synthetic requests offline, then resume only the incomplete one."""

import asyncio

from .workflow import Request, clarify, process


async def main():
    complete, waiting = await asyncio.gather(
        process(
            Request(
                ticket_id=42,
                application="Inventaire",
                team="Achats",
                region="Italy North",
            )
        ),
        process(Request(ticket_id=43, application="Inventaire", team="Achats")),
    )
    for state in (complete, waiting, await clarify(waiting, region="italynorth")):
        print(state.request.ticket_id, state.status, state.message)
        if state.parameters:
            print(state.parameters)


if __name__ == "__main__":
    asyncio.run(main())
