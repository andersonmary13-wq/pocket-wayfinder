# Pocket Wayfinder

Pocket Wayfinder runs a rules-based agent against a privately supplied English Pokémon Red cartridge image. It reads observations from PyBoy and plays through Game Boy button inputs. The unlisted pilot showed the agent battling with Squirtle and returning to Professor Oak with the parcel. The [pilot notes](RELEASE_NOTES.md) record the verified version and acceptance evidence.

## Tools and private files

- Python 3.12 and FFmpeg 7.1 or later with libx264, AAC, TCP, and RTMPS support. Use a TLS-enabled FFmpeg build with a trusted certificate store for YouTube.
- Install the separately maintained PyBoy emulator and Pillow with `pip install -r requirements.txt` in a virtual environment.
- Supply your own unmodified English Red ROM with SHA-1 `ea9bcae617fdf159b045185467ae58b2e4a48b9a`. An existing 32 KiB battery save can seed the first run. A campaign checkpoint takes precedence after one exists.
- Keep the ROM, optional battery save, stream key, translations, and campaign directory outside the checkout. On Linux use `0700` on the campaign directory and `0600` on the key file. Store the key without a trailing newline.
- DejaVu Sans, Liberation Sans, or Arial gives the bilingual panel full coverage. Supply `--font` with a TrueType file path when needed.

## Start with a local capture

From the checkout on a Linux host, substitute your own private paths.

```sh
python3.12 -m venv "$HOME/.local/share/pocket-wayfinder/venv"
. "$HOME/.local/share/pocket-wayfinder/venv/bin/activate"
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
mkdir -m 700 "$HOME/pocket-wayfinder-campaign"
python -m pocket_wayfinder run --rom "$HOME/private-games/red.gb" \
  --state-dir "$HOME/pocket-wayfinder-campaign" --capture --minutes 10
```

Open the resulting `capture-*.mkv`. Check movement, original stereo audio, a conversation, a battle decision, and both languages at a phone-size viewport. Aim for a clean resume from the saved checkpoint. The suite uses independent observations and synthetic inputs where game material would otherwise be required.

## Decisions and translations

The agent observes the current map, party, story flags, menus, and battle state. It chooses a goal and learns local movement edges and blockers from the results of earlier actions. It uses the visible choices, party health, and move PP to select attacks, switch, or heal where supported. This is a rules and search implementation. The same control loop validates each input against the latest observation and writes private JSONL records of the decision and outcome.

The original English dialogue remains on the game screen. The band below shows only the Brazilian Portuguese translation while a game message is visible. Goals, decisions, team stats, and vocabulary entries remain bilingual. Local glossary and pattern rules handle common battle text. Supply `--translations` with a private JSON object mapping individual source strings to reviewed translations. For dialogue, install `requirements-translation.txt` and use `--translation-model` with the extracted [Argos Brazilian Portuguese model](https://argos-net.com/v1/translate-en_pb-1_9.argosmodel) outside the checkout. The package SHA-256 is `1d1cd5e9540c6b38c258bed002a42d3b311b8a189acb74feaa311ef30d175c5b`. Inference runs on the host CPU. The overlay marks pending text and retires it as soon as the observed message changes.

The adapter uses documented [PyBoy interfaces](https://docs.pyboy.dk/api/) and [Pokémon Red memory symbols](https://github.com/pret/pokered/tree/symbols) to interpret live state. The [Jev campaign that reached the Hall of Fame](https://github.com/christianmat/jev-pokemon) served as a behavior reference for verified milestones, recovery from stalls, and long-run sound checks. Pocket Wayfinder uses its own policy, adapter, graphics layout, and tests.

## Full-campaign rehearsal

The full campaign follows the eight gyms, the Victory Road boulder puzzles, the Elite Four, and the Champion. The agent uses cartridge observations for field moves, navigation, recovery, and battle decisions. Use a new state directory to rehearse from a new game. The diagnostic runs as fast as the host allows and records native story milestones.

```sh
python -m scripts.rehearse_campaign --rom "$HOME/private-games/red.gb" \
  --state-dir "$HOME/pocket-wayfinder-full-rehearsal" --max-frames 9000000
```

Re-run the command to continue the same private checkpoint. A frame budget bounds each rehearsal batch. Exit status `0` requires the requested milestone, which defaults to the observed Hall of Fame signal. Exit status `2` means the batch ended before that milestone. Use `--target-event hm01_received` or `--target-event cut_learned` to isolate a segment.

The runtime flag `--until-complete` keeps the campaign running without a time budget. Completion requires the cartridge's Hall of Fame team record and the post-credits marker. The encoder stays on long enough to send the final screen before shutting down. With `--wait-for-start`, the encoder shows the opening screen while the agent waits for the `start --state-dir` command. The start release and checkpoint persist across a supervised restart. Use a fresh state directory for each new event.

## Run and stop

Use one state directory per campaign. A file lock prevents concurrent writers. The emulator state and policy memory are replaced together as one checkpoint. Re-running the same command resumes it automatically. On Linux, a user or system service can supervise this command under a dedicated unprivileged account. Keep its working directory at the checkout and configure one instance only. FFmpeg reconnects within the same run if its output fails.

```sh
python -m pocket_wayfinder status --state-dir "$HOME/pocket-wayfinder-campaign"
python -m pocket_wayfinder stop --state-dir "$HOME/pocket-wayfinder-campaign"
python -m pocket_wayfinder run --rom "$HOME/private-games/red.gb" \
  --state-dir "$HOME/pocket-wayfinder-campaign" --capture --minutes 10
```

For receiver interruption testing, use `--receiver-port` in place of `--capture` with a receiver bound to `127.0.0.1`. The receiver consumes FLV over TCP. Check both stream tracks after stopping and restarting the receiver. Separate emulator and encoder telemetry distinguish a game decision from a media delivery failure.

## Container isolation

`docker build -t pocket-wayfinder-runtime .` builds the dependency image. Mount the exact checkout at `/app`, a private input directory at `/input`, and a distinct writable campaign directory at `/campaign`. The campaign directory must belong to UID `10001` and have mode `0700`. Give the same UID read access to the required input files, with an owner-only mode for the key. This example uses the CPU model and allows no external network access during the rehearsal.

```sh
docker run -d --name wayfinder-rehearsal --network none --read-only \
  --tmpfs /tmp:rw,nosuid,nodev,noexec,size=128m --cap-drop ALL \
  --security-opt no-new-privileges --cpus 2 --memory 1g --pids-limit 128 \
  -v "$PWD:/app:ro" -v "$PWD/../private-input:/input:ro" \
  -v "$PWD/../campaign:/campaign:rw" pocket-wayfinder-runtime run \
  --rom /input/red.gb --state-dir /campaign --capture --minutes 10 \
  --translation-model /input/translate-en_pb-1_9
docker exec wayfinder-rehearsal python -B -m pocket_wayfinder status --state-dir /campaign
docker exec wayfinder-rehearsal python -B -m pocket_wayfinder stop --state-dir /campaign
```

Wait for the container to exit after a stop request. Read `status.json` in the campaign directory on the host after the container has exited. `docker start wayfinder-rehearsal` resumes the same command and checkpoint. Give a live container outbound access for RTMPS only as needed. The system requires no published container ports. Monitor the encoder output count and view the stream externally before interpreting a run as successful.

## YouTube broadcasts

For the actual pilot, choose **Unlisted** on the same YouTube Live event before starting. Use `--youtube-key-file "$HOME/private-games/stream.key"` in place of `--capture`. FFmpeg reads the key from an owner-only temporary preset. The campaign removes the preset on exit. Leave auto-start and auto-stop off if testing encoder reconnection with one event. The viewer link opens the horizontal video. For an exclusively horizontal broadcast, turn off the automatic vertical format in Live Control Room before starting. Confirm picture, audio, and state-based play in the viewer before sharing the link. Stop the campaign, confirm its checkpoint, end the YouTube event, and verify the archive remains unlisted.

For a full campaign, create a separate YouTube event and start the isolated encoder on the remote host with `--until-complete --wait-for-start`. Verify preview audio and video in Live Control Room, start the broadcast, then run `python -m pocket_wayfinder start --state-dir "$HOME/pocket-wayfinder-campaign"` on that host. On a container deployment, run the same command via `docker exec` with `/campaign` as the state directory. Check the public player once the game starts. The campaign can continue after the operator closes the studio or disconnects from the remote host.

- **English title** — Can an AI Beat Pokémon Red? | Episode 1
- **Brazilian Portuguese title** — Uma IA consegue zerar Pokémon Red? | Episódio 1
- **English description** — Watch a custom-built agent play Pokémon Red in real time. The stream shows the agent's current goal, team, and decisions in English and Brazilian Portuguese, along with translated in-game messages.
- **Brazilian Portuguese description** — Acompanhe um agente próprio jogando Pokémon Red em tempo real. A transmissão mostra o objetivo atual, a equipe e as decisões do agente em inglês e português do Brasil, além de traduções das mensagens do jogo.

When the event editor does not offer localized titles, use `Can AI Beat Pokémon Red? | Uma IA zera Pokémon Red?` and include both descriptions in the main description field.
