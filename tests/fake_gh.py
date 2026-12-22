"""A stand-in for `gh` in tests/test_city_data_workflow.py: the data-latest release is $FAKE_GH/state.json.

With FAKE_FAIL_AT=N the Nth call fails, in the way FAKE_FAIL_MODE says: `before` (it had no effect), `after` (it took
effect, then the run died), `partial` (an upload stopped half way) or `garbled` (an upload that reports success, but its
first file arrived damaged). A call the workflow does not make today exits 2."""
import hashlib
import json
import os
import subprocess
import sys

STATE = os.path.join(os.environ["FAKE_GH"], "state.json")
with open(STATE, encoding="utf-8") as f:
    st = json.load(f)
st["n"] += 1
assets = st["assets"]
failing = st["n"] == int(os.environ.get("FAKE_FAIL_AT") or 0)
mode = os.environ.get("FAKE_FAIL_MODE")
args = sys.argv[1:]


def done(code):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f)
    sys.exit(code)


def find(key, value):
    return next((x for x in assets if str(x[key]) == value), None)


def shown():
    return json.dumps({"assets": [{k: v for k, v in x.items() if k != "content"} for x in assets]})


if failing and mode == "before":
    done(1)
if args[:3] == ["release", "upload", "data-latest"]:
    files = args[3:]
    for i, path in enumerate(files):
        name = os.path.basename(path)
        if find("name", name):  # as GitHub does; also what an unexpected option such as --clobber would run into
            done(1)
        with open(path, "rb") as f:
            data = f.read()
        if failing and mode == "garbled" and i == 0:
            data = data[:-1]
        half = failing and mode == "partial" and i == len(files) // 2
        st["next"] += 1
        assets.append({"id": st["next"], "name": name, "state": "starter" if half else "uploaded",
                       "digest": None if half else "sha256:" + hashlib.sha256(data).hexdigest(),
                       "content": data.decode("latin-1")})
        if half:
            done(1)
elif args[:3] == ["release", "view", "data-latest"]:
    if "--jq" in args:
        subprocess.run(["jq", "-r", args[args.index("--jq") + 1]], input=shown(), text=True, check=True)
elif args[:3] == ["release", "download", "data-latest"]:
    asset = find("name", args[args.index("-p") + 1])
    if not asset:
        done(1)
    with open(args[args.index("-O") + 1], "wb") as f:
        f.write(asset["content"].encode("latin-1"))
elif args[:2] == ["issue", "list"]:
    subprocess.run(["jq", "-r", args[args.index("--jq") + 1]], input=json.dumps(st.get("issues", [])), text=True, check=True)
elif args[:2] in (["issue", "create"], ["issue", "comment"]):
    st["said"] = args[1:]
elif args == ["api", "repos/o/r/releases/tags/data-latest"]:
    print(shown())
elif args[:2] == ["api", "-X"] and args[3].startswith("repos/o/r/releases/assets/"):
    asset = find("id", args[3].rsplit("/", 1)[1])
    if not asset:
        done(1)
    if args[2] == "DELETE":
        assets.remove(asset)
    elif args[2] == "PATCH" and args[4] == "-f" and args[5].startswith("name="):
        if find("name", args[5][5:]) not in (None, asset):  # a taken name is refused
            done(1)
        asset["name"] = args[5][5:]
    else:
        done(2)
else:
    done(2)
done(1 if failing and mode != "garbled" else 0)
