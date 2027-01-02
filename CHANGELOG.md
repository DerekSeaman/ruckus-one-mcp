# Changelog

What changed for people who use this server, newest first.

## [1.2.0] - 2027-01-01

Event lists and client details are about a quarter smaller, because they no longer say the same
thing twice. Long event searches are also much faster. Your setup stays the same.

### Fixed

- **Long event searches no longer run until your MCP client gives up.** Searching or counting by AP
  or network name looked up those names for every event. Now each is looked up only a few times. If
  RUCKUS One is still too slow, you get the events that arrived and a warning about what is missing.

### Changed

- **Events no longer repeat themselves.** When an event gives an AP's name, `list_events` leaves out
  the AP's MAC address and serial number. When a client has an alias, it leaves out the hostname.
  You can still search by all of them.
- **Client details list each event once.** `get_client_details` now has the newest problems in
  `latest_problems` and the newest other events in `latest_other_events`. Before, `latest` could
  repeat the problems.

### Upgrading

- **If a saved prompt or script needs those IDs from `list_events`,** have it use `detail="full"`.
- **If a script reads `latest` from `get_client_details`,** change it to `latest_other_events`.

## [1.1.0] - 2027-01-01

This version uses far fewer of your AI model's tokens when it lists clients or looks for patterns
in events. There are no new tools, and your setup stays the same.

### Added

- **Count events instead of listing them.** `list_events` can now count events by AP, channel,
  client, network, switch, event type, severity, day or hour, in any combination. Every matching
  event is counted, but only the totals go to the AI model. Try asking:
  - "Count this week's jamming warnings by AP, channel and hour of day."
  - "Which clients had the most events in the last three days?"

### Changed

- **Client lists are shorter.** `list_clients` now gives a summary of each client: name, MAC and IP
  address, AP or switch port, network and signal. You can still search by any field, including ones
  the summary leaves out, such as the operating system.

### Savings

These are estimates from simulated data. Yours depend on your network and AI model.

| Answer | 1.0.0 | 1.1.0 |
| --- | --- | --- |
| A list of 36 Wi-Fi clients | 9,257 tokens | 2,259 tokens |
| A week of 171 events, by AP and channel | 14,750 tokens | 62 tokens |
| The same events, by AP, channel and hour | 14,750 tokens | 606 tokens |

### Upgrading

- **Do you have saved prompts or scripts that use `list_clients`?** If they need details such as
  traffic, VLAN, BSSID or operating system, have them use `detail="full"`. It returns every field,
  as in 1.0.0. In a normal chat, just ask for what you want.
- **If you cloned this repository,** run `git pull` on `main`, then restart your MCP client.
- **If you use Docker,** pull `ghcr.io/derekseaman/ruckus-one-mcp:1.1.0`, then restart your MCP
  client.

## [1.0.0] - 2027-01-01

The first release of this fork. It adds 11 read-only tools for troubleshooting Wi-Fi. See the
[release notes][1.0.0].

[1.2.0]: https://github.com/DerekSeaman/ruckus-one-mcp/releases/tag/v1.2.0
[1.1.0]: https://github.com/DerekSeaman/ruckus-one-mcp/releases/tag/v1.1.0
[1.0.0]: https://github.com/DerekSeaman/ruckus-one-mcp/releases/tag/v1.0.0
