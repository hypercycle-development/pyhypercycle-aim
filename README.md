# pyhypercycle-aim

The Python library that HyperCycle AIMs are built on.

An AIM is an AI model wrapped in an HTTP API and packaged as a Docker
container, which a HyperCycle node can install and call. This library provides
the server that API runs on: routing, the manifest a node reads to discover what
the AIM does, CORS-correct responses, and the cost reporting a node bills
against.

You write a class with one method per endpoint. The library handles the rest.

## Install

Not on PyPI. Install from git:

```bash
pip install -e git+https://github.com/hypercycle-development/pyhypercycle-aim.git#egg=pyhypercycle_aim
```

## A minimal AIM

```python
from pyhypercycle_aim import SimpleServer, JSONResponseCORS, aim_uri

class Greeter(SimpleServer):
    manifest = {
        "name": "Greeter",
        "short_name": "greet",
        "version": "0.1",
        "license": "MIT",
        "author": "you",
    }

    @aim_uri(
        uri="/greet",
        methods=["POST"],
        endpoint_manifest={
            "input_body": {"name": "<Text>"},
            "output": "<JSON>",
            "documentation": "Say hello to someone.",
        },
    )
    async def greet(self, request):
        body = await request.json()
        return JSONResponseCORS({"greeting": f"hello, {body['name']}"})

if __name__ == "__main__":
    Greeter().run(uvicorn_kwargs={"port": 4000, "host": "0.0.0.0"})
```

That serves `POST /greet` on port 4000, and a `/manifest.json` describing it,
which is what a node reads to find out what the AIM offers.

## The three server classes

Pick by how long a call takes.

| class | for |
|---|---|
| `SimpleServer` | Endpoints that return quickly. |
| `SimpleQueue` | A synchronous job that blocks, such as model inference. `await self.add_job(fn, *args)` runs it off the event loop so the server stays responsive. |

Most AIMs want `SimpleQueue`.

⚠️ There is a third class, `AsyncQueue`, intended for work too long to hold a
connection open for — the caller would get a job number and poll for the
result. **It does not currently run**: `run()` registers a bare `queue_startup`
rather than the bound method, `self.jobs` is never initialised, and `result()`
reads a `job_number` that is not in scope. Treat it as unfinished rather than
as an option.

## Endpoints and the manifest

`@aim_uri` registers a method as an endpoint and records what it does:

- `uri` — the path.
- `methods` — `["GET"]`, `["POST"]`, or both.
- `endpoint_manifest` — a description of the inputs and outputs, published in
  `/manifest.json`. `documentation` and `example_calls` are what make an AIM
  usable by someone who did not write it, so fill them in.

The class's `manifest` attribute carries the AIM-level fields: `name`,
`short_name`, `version`, `author`, `license`, `documentation_url`,
`terms_of_service`.

## Responses

Return one of these rather than a bare value, so CORS headers and costs are set
correctly:

- `JSONResponseCORS(data, costs=...)`
- `HTMLResponseCORS(data, costs=...)`
- `FileResponseCORS(filedata, filename, media_type=...)`

`costs` is passed through to a `costs` header as JSON, unexamined — the shape is
the node's contract rather than this library's. In practice that means a list of
entries naming a `currency` and the units used, which a node reads to bill the
caller. An endpoint declared public need not charge.

## Also in the box

- **Storage and disks** (`storage`, `disks`) — helpers for AIMs that need a
  working area on the node.
- **Subscriptions** (`subscription`) — for AIMs sold by subscription rather
  than per call.
- **SSH port manager** (`ssh_port_manager`) — allocates ports for AIMs that
  tunnel.
- **`hypercycle_client`** — a client for talking to a node's API.

## Generating an AIM instead of writing one

[`aim-py-gen`](https://github.com/hypercycle-development/aim-py-gen) writes the
class above for you from a description of your model, along with its
Dockerfile, dependency list and a test script. If your model is a Python object
with a method you call per request, start there.

## Licence

Apache License 2.0 — see `LICENSE` and `NOTICE`.
