# Setting up tracing and Phoenix

OpenTelemetry carries the records, OpenInference gives them the fields of an AI call, and Phoenix stores and shows them. The first two are Apache 2.0; Phoenix is free to host yourself under the Elastic License 2.0. Tried with Phoenix 23.5.0, `arize-phoenix-otel` 0.17.5 and `openinference-instrumentation-anthropic` 3.4.3 in December 2026. Look up the current versions and [the documentation](https://arize.com/docs/phoenix/self-hosting) before you plan, and pin what you choose.

`<phoenix> facts` says whether Docker runs, which ports are free and whether a Phoenix already runs. Another project's Phoenix on port 6006 is common: never stop it or change it. Choose the free port, or use it with its own project name if the person chose that.

## In Docker

A compose file of its own, such as `compose.phoenix.yaml`, so that it does not mix with the services of the app:

```yaml
# Phoenix shows the recorded AI calls: http://127.0.0.1:6006
# Only this computer can reach the port, which is why the login is off. Turn it on before you open the port to others.
services:
  phoenix:
    image: arizephoenix/phoenix:version-23.5.0
    restart: unless-stopped
    ports:
      - "127.0.0.1:6006:6006"
    environment:
      PHOENIX_WORKING_DIR: /mnt/data
      PHOENIX_ENABLE_AUTH: "false"
      PHOENIX_DEFAULT_RETENTION_POLICY_DAYS: "30"
      PHOENIX_TELEMETRY_ENABLED: "false"
    volumes:
      - phoenix_data:/mnt/data
volumes:
  phoenix_data:
```

- **The image asks for a login unless told otherwise**, and then refuses the app's traces with status 401 while its page looks fine. Either switch the login off as above, with the port bound to `127.0.0.1`, or keep it on, have the person create an API key in Phoenix, and give it to the app as `PHOENIX_API_KEY`. For anything other people can reach, keep it on.
- Without `PHOENIX_WORKING_DIR` and the volume, the records are gone when the container is replaced. Records are kept for ever unless a number of days is set.
- The first start takes up to a minute. An app in another container reaches it by its service name on a shared network, not by `127.0.0.1`.

## As a local program

Never install the Phoenix server into the project's own environment: it brings about 150 packages. With uv, it needs no install step:

`uvx --from arize-phoenix==23.5.0 phoenix serve`

or `python -m venv` outside the repository and `pip install arize-phoenix==23.5.0`, then `phoenix serve`. It listens on this computer only and asks for no login. Settings are environment variables: `PHOENIX_PORT`, `PHOENIX_GRPC_PORT` (default 4317; choose a free one too, because it can start beside another Phoenix on the same port without a warning), `PHOENIX_WORKING_DIR` (default `~/.phoenix`), and the two for retention and telemetry above.

It has to outlive this session, so make it a `you` substep: give the exact commands for their terminal, and let the next substep of yours check that it answers.

## In the app

Python: `phoenix.otel.register(project_name=..., endpoint="<address>/v1/traces", protocol="http/protobuf", batch=True)`, then the OpenInference instrumentor of the client the project uses, called with that provider. Node: `register({ projectName, url })` of `@arizeai/phoenix-otel` with the OpenInference instrumentation of the client; read its documentation, since this was not tried here. Another language: plain OpenTelemetry over HTTP to `<address>/v1/traces`.

- Put it in one small new file that is called before the first model call. The line that calls it, and what is needed for the prompt version and request ID, is all that changes in the software; name those files under `app`. Turn it on with a setting such as `PHOENIX_COLLECTOR_ENDPOINT`, so that tests and other computers do not need Phoenix.
- Name the instrumentor. `auto_instrument=True` picks up whatever is installed.
- HTTP needs only the port of the page; gRPC needs a second one, which is often taken.
- `batch=True` sends in the background. A script that ends early calls `force_flush()` on the provider. A failure to record is logged and never breaks a request.
- Prompt version and request ID do not come by themselves: `using_attributes(prompt_template_version=..., session_id=..., metadata={"request_id": ...})` from `openinference.instrumentation`, around the call.
- Hidden texts: `OPENINFERENCE_HIDE_INPUTS=true` and `OPENINFERENCE_HIDE_OUTPUTS=true`. Masking parts of a text needs code of the project; test it with invented data.
- A framework with its own tracing, such as LangChain or LlamaIndex, has its own OpenInference package. Do not record the same call twice.

## Checks

- `<phoenix> up --url <address>`: it answers and accepts requests. A page that opens is not enough, because of the login.
- `<phoenix> trace --url <address> --project <name> --needs input,output,model,version,cost,time`: one call of the last 15 minutes has all of these. For hidden texts, `--needs model,cost,time --lacks input,output`. `error` needs a call that failed on purpose. It prints the names of the fields, never the texts.
- For the test call, use a stand-in for the model: a small local server that answers like the provider's API, with the client's base address pointing to it. It costs nothing and goes through the real client, so the real instrumentation runs. Keep the script in the repository; it is also the quickest way to see whether tracing still works.
- The app still answers when Phoenix is off: the same test call with an address where nothing listens.
- Then the person opens Phoenix and finds the call. This is their check, not yours.
