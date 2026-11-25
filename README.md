# CIA 2010 websites dump

A dump of the CIA 2010 covert communication websites from the Wayback Machine https://ourbigbook.com/cirosantilli/cia-2010-covert-communication-websites

Downloaded with: https://github.com/cirosantilli/cirosantilli.github.io/blob/dev/cia-2010-covert-communication-websites/download-websites.sh

After the CIA websites have been downloaded, you can obtain external resources that they rely on from Wayback Machine with:

```
./download_external_resources.py
```

One notable thing that this downloads are feed2js news feeds which many of the websites used and displayed prominently. We don't expect much insight to come from this, but it makes local reconstructions much nicer, just like the Wayback Machine is able to do itself.

The HTML files can't be viewed nicely directly: viewing them requires a replay server which tries to pick the nearest timed archive of all dependencies of the page, e.g. .css, images, etc. This is exactly what the Wayback Machine does. A replay server compatible with this repo can be found at: https://github.com/cirosantilli/cirosantilli.github.io/blob/dev/bin/wayback-machine-replay-server with:

```
wayback-machine-replay-server .
```

Ideally you should also download archived external resources to make sites less broken:

```
cd ..
git clone https://github.com/cirosantilli/cia-2010-websites-dump-external
cd cia-2010-websites-dump
wayback-machine-replay-server . ../cia-2010-websites-dump-external
```

When file or directory names are too long for regular filesystems, the downloader tries hashing just the query string first. [meta.json](meta.json) indexes external captures. It stores URL overrides, redirect aliases, and MIME types or charsets that the replay server cannot infer from the saved paths. A capture with no overrides has an empty entry. The downloader converts earlier indexes when it starts.
