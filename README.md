# RUCKUS One MCP server

[![Checks](https://github.com/DerekSeaman/ruckus-one-mcp/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/DerekSeaman/ruckus-one-mcp/actions/workflows/checks.yml)

An [MCP](https://modelcontextprotocol.io) server for RUCKUS One, Ruckus's cloud network
management. It lets Claude and other MCP clients look up venues, APs, switches, clients and
Wi-Fi networks, reboot APs, upgrade switch firmware, and change Wi-Fi network and switch port
settings.

This is an unofficial project. It is not affiliated with or supported by Ruckus Networks.

## What this fork adds

This is a fork of [cfhawaii/ruckus-one-mcp](https://github.com/cfhawaii/ruckus-one-mcp) with more
lookups for troubleshooting Wi-Fi. Everything it adds is read-only.

- **Find a client by name:** look one up by alias, hostname, MAC or IP address. Client, event and
  alarm lists show saved aliases and can be searched by them.
- **Client details:** AP, BSSID, band, channel, RSSI, SNR, noise floor, traffic and recent
  problems in one answer, with the age of the reading.
- **Roaming history:** moves between APs, band changes, time on each AP, and bouncing between two
  APs.
- **Wi-Fi Calling setup:** profiles, QoS priority, carrier gateways and the networks that use them.
- **Where a Wi-Fi network is active:** its bands, VLAN and schedule in each venue and AP group.
- **Radio and steering settings:** channels, width, power, load balancing, sticky client steering
  and client admission control.
- **Smaller answers:** client lists are short unless you ask for every field, and events can be
  counted by AP, channel, client, day or hour without the AI model reading each one.
- **Problem summary:** active alarms and recent problem events by type, AP, network and client.

Things to ask:

- "Show the Wi-Fi details for Alex's phone."
- "How has the living room TV roamed in the last 24 hours?"
- "Is anything wrong with the Wi-Fi today?"
- "Count this week's jamming warnings by AP, channel and hour of day."
- "Which networks are on 6 GHz, and what channel width does the office AP use?"
- "Which carriers are in my Wi-Fi Calling profiles, and what priority do they get?"

## Tools

| Tool | What it does |
| --- | --- |
| `list_venues` | Venues |
| `list_aps`, `get_ap` | APs with status, venue, address and client count; radios and LAN ports |
| `list_switches`, `get_switch` | ICX switches with status, venue and details |
| `list_switch_ports`, `get_switch_port` | Ports with link, VLANs, PoE and neighbor; port settings |
| `list_switch_firmware` | Each switch's firmware, the version RUCKUS recommends and planned upgrades |
| `list_switch_backups` | The configuration backups RUCKUS One holds for a switch |
| `list_clients` | Clients, `wireless` or `switch`: a short summary of each, or every field with `detail="full"` |
| `list_client_aliases` | Every saved client alias, whether or not the client is online |
| `get_client_details` | One client by alias, MAC, hostname or IP: AP, BSSID, channel, signal, traffic and recent problems |
| `check_client_quality` | Several readings of a client's signal and traffic over up to a minute, and how old they are |
| `get_client_roaming` | A client's moves between APs and bands, time on each AP, and quick bounces |
| `list_wifi_networks`, `get_wifi_network` | Wi-Fi networks and their settings |
| `get_wifi_network_deployment` | The bands, VLAN and schedule of a Wi-Fi network in each venue and AP group |
| `list_wifi_calling_profiles`, `get_wifi_calling_profile` | Wi-Fi Calling profiles with QoS priority, carrier gateways and networks |
| `list_wifi_calling_carriers` | The carrier gateways RUCKUS has predefined |
| `get_radio_settings` | Channel, width and power settings of an AP or venue |
| `get_steering_settings` | Load balancing, sticky client steering and admission control of an AP or venue |
| `get_network_problems` | Active alarms and recent problem events, counted by type, AP, network and client |
| `list_events` | What happened to clients, APs, switches and Wi-Fi networks, up to 90 days back, or counts by AP, channel, client, hour and more with `group_by`. `detail="full"` adds IDs of things already named |
| `list_alarms` | Active or cleared alarms |
| `ping_from_ap`, `traceroute_from_ap` | Tests run by an AP toward an address you give |
| `reboot_ap` | **Change:** reboots one AP |
| `update_wifi_network` | **Change:** name, SSID, description, on/off, VLAN, password, hidden SSID, client isolation, client limit |
| `set_switch_port` | **Change:** name, on/off, PoE, untagged and tagged VLANs, speed |
| `back_up_switch` | **Change:** saves a backup of one switch's configuration |
| `upgrade_switch_firmware` | **Change:** upgrades one switch, now or in a later time slot |
| `cancel_switch_upgrade` | **Change:** cancels a planned upgrade of one switch |

Apart from backups and upgrades, it can't create anything, and it can't delete anything.

## Requirements

- [uv](https://docs.astral.sh/uv/) (it installs Python 3.11 or later if needed)
- A RUCKUS One tenant where you can create an application token

## Setup

1. In RUCKUS One, go to Administration > Account Management > Settings and click **Add
   Application Token**. The scope decides what the server may do: choose Administrator to make
   changes, or Read-Only for lookups. Copy the client ID and client secret.

2. Clone this repository, then create your credentials file in its folder:

   ```bash
   cp .env.example .env
   chmod 600 .env
   ```

3. Edit `.env`:

   | Variable | Value |
   | --- | --- |
   | `R1_CLIENT_ID` | Client ID of the application token |
   | `R1_CLIENT_SECRET` | Client secret, in single quotes |
   | `R1_TENANT_ID` | The long ID in your dashboard's address, just before `/t/` |
   | `R1_REGION` | `na`, `eu` or `asia` |

4. Add the server to your client, replacing `/path/to/ruckus-one-mcp` with the full path of the
   folder.

   **Claude Code**

   ```bash
   claude mcp add --scope user ruckus-one -- uv --directory /path/to/ruckus-one-mcp run --env-file .env ruckus_one.py
   ```

   **Claude Desktop**, in `claude_desktop_config.json`. If Claude can't find `uv`, use the
   full path that `which uv` prints.

   ```json
   {
     "mcpServers": {
       "ruckus-one": {
         "command": "uv",
         "args": ["--directory", "/path/to/ruckus-one-mcp", "run", "--env-file", ".env", "ruckus_one.py"]
       }
     }
   }
   ```

   **Hermes Agent**, in the agent's MCP settings. If other servers are already listed, add only the
   `"ruckus-one"` entry next to them. Put the four `R1_` values in that agent's `.env` instead of
   this folder's: `~/.hermes/.env`, or `~/.hermes/profiles/<name>/.env` for a named profile.

   ```json
   {
     "mcpServers": {
       "ruckus-one": {
         "command": "uv",
         "args": [
           "--directory",
           "/path/to/ruckus-one-mcp",
           "run",
           "--frozen",
           "ruckus_one.py"
         ],
         "env": {
           "R1_CLIENT_ID": "${R1_CLIENT_ID}",
           "R1_CLIENT_SECRET": "${R1_CLIENT_SECRET}",
           "R1_TENANT_ID": "${R1_TENANT_ID}",
           "R1_REGION": "${R1_REGION}"
         }
       }
     }
   }
   ```

5. Restart the client. After changing `.env`, restart it again.

### With Docker instead

Each release is also a [container image](https://github.com/DerekSeaman/ruckus-one-mcp/pkgs/container/ruckus-one-mcp)
for Intel/AMD and ARM, so you need neither uv nor a copy of this repository. Create the
application token as above, then add the server to your client like this:

```json
{
  "mcpServers": {
    "ruckus-one": {
      "command": "docker",
      "args": [
        "run", "--rm", "-i",
        "-e", "R1_CLIENT_ID", "-e", "R1_CLIENT_SECRET", "-e", "R1_TENANT_ID", "-e", "R1_REGION",
        "ghcr.io/derekseaman/ruckus-one-mcp:1"
      ],
      "env": {
        "R1_CLIENT_ID": "your client ID",
        "R1_CLIENT_SECRET": "your client secret",
        "R1_TENANT_ID": "your tenant ID",
        "R1_REGION": "na"
      }
    }
  }
}
```

The tag `:1` is the newest 1.x release. Use a full version, such as `:1.0.0`, to stay on that one.

This keeps the client secret in your client's settings file, so keep that file private. Hermes
Agent can read the values from its `.env` instead, as shown above.

## How changes work

- Without `confirm=true`, a change tool changes nothing and returns a preview.
- With it, the tool sends the change. For Wi-Fi networks and ports, it then waits up to a minute
  for RUCKUS One to finish, reads the settings back and reports anything that differs.
- **`confirm` is not a lock:** the AI model sets it. Keep your client's approval prompt on for
  every tool marked **Change** above.
- A Wi-Fi network edit applies in every venue that uses the network. It is refused if RUCKUS One
  doesn't return the current password, because sending the settings back could erase it.
- After a reboot, RUCKUS One can take several minutes to show the AP's new state.

## Upgrading a switch

- The preview shows the current and new versions and which ports are in use. The switch
  restarts, so everything connected through it goes offline, and devices it powers restart too.
- After the restart, the switch may update its PoE firmware too. Until that is done, about 10
  minutes in our test, it powers no devices. Leave the switch powered on.
- Each request is for one switch, never a whole venue. Downgrades are refused.
- RUCKUS One backs up the configuration before it upgrades, and stops if that fails.
- To upgrade later, give a date and a two-hour slot in the venue's time zone. A planned upgrade
  can be cancelled, but not one that has begun.
- Restoring a backup is left to the dashboard.

## Troubleshooting a client

Ask something like "why did my laptop drop off Wi-Fi this morning?" The model can check the
client's connects, disconnects and failed sign-ins with `list_events`, then the AP's events and
alarms for the same time. `ping_from_ap` and `traceroute_from_ap` show what the AP itself can
reach, such as its gateway or DNS server.

`get_client_roaming` is built from events. RUCKUS One records a move to another AP and a move to
another band as the same event, so the tool tells them apart by the AP's name.

**Readings can be several minutes old.** RUCKUS One refreshed a client about every six minutes on
the tenant we tested. `get_client_details` and `check_client_quality` say how old a reading is.

**Long event searches can be slow.** They are read one or two days at a time, and a late answer is
asked for once more. If part of the period still can't be read, the result has a warning that says
which part.

**Wi-Fi Calling:** the server can show how calls are set up, but not whether a call is recognized or
prioritized. RUCKUS One's API describes a status for each client, but on the tenant we tested it
sent none for any client, even while a phone had Wi-Fi Calling traffic. A missing status does not
mean that Wi-Fi Calling is off.

RUCKUS One's public API has no lookup for **AI incidents**, so this server can't list them. See
them in the dashboard under AI Assurance, or have RUCKUS One send them to a
[webhook](https://docs.ruckus.cloud/webhooks/incidents).

## Security

- **Limited requests:** apart from signing in, the server can only send the requests listed in
  `READS`, `WRITABLE` and `TESTS` in `ruckus_one.py`. The only AP commands it sends are reboot,
  ping and traceroute. Firmware requests must name exactly one switch.
- **Switch backups:** the server lists them but leaves out their contents, which include password
  hashes and keys.
- **Data goes to your MCP client:** results include device names, MAC and IP addresses, serial
  numbers, usernames and venue addresses, and the client passes them to its AI model.
  Passwords and passphrases in results are hidden, but a new Wi-Fi password that you ask it to
  set does pass through the model.
- **Sign-in failures:** the server stops after one rejected sign-in. Correct `.env` and restart
  it.

## What has been tested

- **On a live tenant (North America):** sign-in; lookups of venues, APs, wireless clients, Wi-Fi
  networks, switches and their ports, firmware and backups, events and alarms; ping and
  traceroute from an AP; changing a Wi-Fi network's description; rebooting an AP; backing up
  a switch and upgrading its firmware; and previews of switch port changes.
- **Only against a simulated RUCKUS One:** making switch port changes, scheduling or cancelling an
  upgrade, failed client connections, and the other Wi-Fi network settings.
- **Added in this fork, on a live tenant (North America):** aliases, client details and the age of
  readings, client quality, roaming, Wi-Fi Calling profiles, network deployment, radio and steering
  settings, the problem summary, event searches over 90 days, and event counts by AP, channel, day
  and hour.
- **Added in this fork, only against a simulated RUCKUS One:** the list of predefined Wi-Fi Calling
  carriers, and what happens when an event search gets a late answer or none.
- **Not tested:** the Europe and Asia regions.

## Working on this project

The tests use a simulated RUCKUS One, so they need no credentials and change nothing:

```bash
uv run --group dev pytest --cov
uv run --group dev ruff check .
uv run --group dev mypy
```

GitHub runs these on every push to `main` and every pull request, on Python 3.11 to 3.14. It also
checks the workflows, the README, known vulnerabilities and the container image, and looks for
security problems with CodeQL. Test coverage must stay at 90% or more.

## License

[MIT](LICENSE)
