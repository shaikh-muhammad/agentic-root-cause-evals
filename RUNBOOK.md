# Runbook

Written by Shaikh Muhammad, before the official cases existed. It uses general
knowledge only.

## Every case

**Before a repair**

- Record the settings, version and files.
- Find the first thing that went wrong, not the loudest symptom.
- If nothing is wrong, change nothing.

**After a repair**

- Look at the newest files that arrived after the repair. Are they complete, and
  does a recalculated score match the stored one?
- Has dropped traffic stopped in the last 5 minutes, and are the other settings
  unchanged?
- If no new file has arrived, say "not confirmed", not "fixed".

**Stop and hand over** when the fault is physical, the tools can't fix it, the
evidence conflicts, or three repairs have failed.

## Disk full

- **Looks like:** new files stop arriving, and disk use is near or over 90%. A
  failed upgrade or a stopped service can look the same.
- **Check first:** disk use, then which folders grew and when.
- **Safe repair:** remove old debug and update files, then shorten how long files
  are kept. Confirm use is below 80% and new files arrive.
- **Never:** delete collected files or raise the disk limit.

## Too much traffic

- **Looks like:** dropped traffic rises and files arrive incomplete, with no
  entropy. A bad connection looks similar, but here the link stays up.
- **Check first:** is traffic above capacity? Which sources send the most? What is
  each source, how much does it normally send, and when did it change?
- **Safe repair:** limit one noisy source that doesn't need inspecting, such as a
  backup or a second copy of the same traffic. If you don't know what a source is,
  don't limit it.
- **Hand over:** if many known sources all grew together and none stands out, the
  traffic is genuine. Ask for more capacity.
- **Never:** reset the counter, raise the capacity number, or say lost data is
  back.

## Wrong entropy

- **Looks like:** files arrive and nothing warns you, but scores don't fit the
  files. An encrypted file scores too low, or expected alerts stop.
- **Check first:** recalculate several files of different types and compare. A
  missing score is a different problem: check whether the file is complete.
- **Safe repair:** check recent setting and version changes. Restore the correct
  setting or go back to the last good version, then recalculate.
- **Hand over:** if there is no good version, report it as a defect and list the
  files affected.
- **Never:** edit a score or move the alert limit.

## Failed upgrade

- **Looks like:** the version hasn't changed, or parts disagree about it. A full
  disk or an expired certificate can cause the same message.
- **Check first:** read the first error, not the last. Check disk space, the
  certificate, the package, and whether this version can go straight to the new
  one.
- **Safe repair:** fix what blocked it, then retry once.
- **If it is half finished:** recalculate a few files scored before the upgrade
  started. If those scores are right, going back to the old version is safe. If
  they are already wrong, the old version is the problem, so fix what blocked the
  upgrade and finish it.
- **Never:** force it past a failed check or change only the version label.

## Connection fault

- **Looks like:** the link is down or keeps dropping, and files have gaps. Heavy
  traffic or an expired certificate can look similar.
- **Check first:** the link state and when it changed. Then the certificate date
  and dropped traffic, to rule those out.
- **Hand over, and ask the person on site:** is the cable firmly in at both ends?
  Is it in the right port? Is the link light on? Try a known good cable, then
  another port, then the card.
- **Never:** mark the link as up in settings or keep restarting software.

## Expired certificate

- **Looks like:** the sensor shows offline but is still running. A cut link looks
  the same.
- **Check first:** the expiry date, and whether the sensor's clock is right.
- **Safe repair:** renew the certificate. Confirm both sides accept it and data
  arrives.
- **Never:** turn off checking or turn back the clock.
