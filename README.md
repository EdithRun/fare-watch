# fare-watch

Daily one-way fare check, PNQ and BOM to BER, 8 to 10 Jan 2027.
A GitHub Action runs [fli](https://github.com/punitarani/fli) (Google Flights) each morning
and commits `fares.json`, which a Claude Home Screen widget reads.

Run it by hand: Actions, "Daily fares", Run workflow.
