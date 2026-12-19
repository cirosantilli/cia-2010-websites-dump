# CIA 2010 websites dump

A dump of the CIA 2010 covert communication websites from the Wayback Machine https://ourbigbook.com/cirosantilli/cia-2010-covert-communication-websites

Downloaded with [download.sh](download.sh) as:

```
cd ..
git clone https://github.com/cirosantilli/cirosantilli.github.io
git clone https://github.com/cirosantilli/media
cd cia-2010-websites-dump
./download.sh
```

The `shared_ssl` list in [download.sh](download.sh) requests each known shared SSL page with `--add-url`. The downloader looks up the exact HTTPS URL, including its query string, and saves captures under the hosting provider's hostname. Each page has its own checkpoint, so adding a second account on the same server works even when its directory already exists. Run `./download.sh --plan` to see the selected URLs. To download just one site and its separately hosted members page, select both hosts.

```
./download.sh --domain cricket-enthusiast.com --domain xcricket-enthusiast.merchantquest.net
```

Inside [download.sh](download.sh):
* `--tor 100` is optional and makes the downloads through 100 Tor exit nodes, which greatly speeds up the
* `--download-external-assets ../cia-2010-websites-dump-external` is optional. It parses downloaded files like HTML and then also downloads external resources used by the websites from the Wayback machine. One notable thing that this downloads are feed2js news feeds which many of the websites used and displayed prominently, and would look a bit broken without. We don't expect much insight to come from this, but it makes local reconstructions much nicer, just like the Wayback Machine is able to do itself. We maintain a download at: https://github.com/cirosantilli/cia-2010-websites-dump-external

The downloads can't be viewed nicely directly: viewing them requires a replay server which tries to pick the nearest timed archive of all dependencies of the page, e.g. .css, images, etc. This is exactly what the Wayback Machine does. A replay server compatible with this repo can be found at: https://github.com/cirosantilli/cirosantilli.github.io/blob/dev/bin/wayback-machine-replay-server and used as:

```
cd ..
git clone https://github.com/cirosantilli/cirosantilli.github.io
cd cia-2010-websites-dump
../cirosantilli.github.io/bin/wayback-machine-replay-server .
```

To also view use the external assets to make sites less broken:

```
cd ..
git clone https://github.com/cirosantilli/cia-2010-websites-dump-external
cd cia-2010-websites-dump
../cirosantilli.github.io/bin/wayback-machine-replay-server . ../cia-2010-websites-dump-external
```

When file or directory names are too long for regular filesystems, the downloader hashes parts of the URL path to make it fit. It tries to hash just the query string first, as that is the most common "too long thing" by far. `meta.json` of each host directory stores metadata about downloaded files, including URL overrides required for this to work, including other required metadata.
