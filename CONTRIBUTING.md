# Contributing to LiveOSCQuery

LiveOSCQuery is written and maintained by one person, Julien Bayle. Reports
from other setups are what helps most. Everyone taking part follows the
[code of conduct](CODE_OF_CONDUCT.md).

## Report a problem

Look at [Troubleshooting](docs/install.md#troubleshooting) and
[Limits](docs/limits.md) first, then open an
[issue](https://github.com/gluon/LiveOSCQuery/issues) with:

- the version of LiveOSCQuery, of Live and of macOS or Windows;
- the client you use (Max, TouchDesigner, a script, the OSCQuery Inspector,
  another one) and its version;
- what you did, what you expected, what happened;
- the address concerned, for example `/live/tracks/0/mixer_device/volume/value`;
- what the script wrote in Live's log:

  ```bash
  grep "LiveOSCQuery: " ~/Library/Preferences/Ableton/Live\ */Log.txt | tail -50
  ```

Read the log lines before you paste them: they can hold addresses of your
network and names from your set.

A setup that works is worth an issue too, above all on Windows, which is not
tested yet, and with TouchDesigner on Windows or on another machine than
Live's.

## Report a security problem

Do not open a public issue. Write to julien.bayle@gmail.com.

## Suggest a change

Open an issue that says what you want to do and why, before you write any
code. **A pull request is read only when its issue was agreed first**; one
that comes without is closed, whatever its quality. This keeps the tool small
enough for one person to maintain.

Once it is agreed:

1. Branch from `main`, one subject per branch.
2. Read [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md): the linked install, the
   reload, the tools and the tests.
3. Add a test that fails without your change, and run them all:

   ```bash
   python3 -m unittest discover tests
   ```

4. Add a line to [CHANGELOG.md](CHANGELOG.md), and change the README or
   its page in `docs/` if a user sees the difference.
5. Say in the pull request what you checked in Live, in which version, and
   what you could not check.

`vendor/` holds unmodified copies: a change there is refused. Report the
problem in an issue instead.

## License

What you contribute is published under the MIT license of the project
([LICENSE.md](LICENSE.md)). Contribute only what you have the right to give
under it.
