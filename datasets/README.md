# Datasets

Footage used for testing and evaluation.

**The video files are not included in this repo.** They are large and are
gitignored (`*.mp4`, `*.mov`, `*.mkv`, `*.webm`, `*.avi` are ignored repo-wide).
This table is the record of what was used, so anyone cloning the project can get
the same material themselves.

## OSIRIS-REx interview clips

| video | speaker | source URL | approx. duration | licence |
|---|---|---|---|---|
| `OSIRIS-REx_Interviews_Dante_Lauretta.mp4` | Dante Lauretta | https://svs.gsfc.nasa.gov/cgi-bin/details.cgi?aid=12347 | 10:06 | NASA media, generally not subject to US copyright; credit NASA's Goddard Space Flight Center |
| `OSIRIS-REx_Interview_Jason_Dworkin.mp4` | Jason Dworkin | https://svs.gsfc.nasa.gov/cgi-bin/details.cgi?aid=12347 | 9:09 | NASA media, generally not subject to US copyright; credit NASA's Goddard Space Flight Center |
| `OSIRIS-REx_Interview_Tim_Haltigin.mp4` | Tim Haltigin | https://svs.gsfc.nasa.gov/cgi-bin/details.cgi?aid=12347 | 9:32 | NASA media, generally not subject to US copyright; credit NASA's Goddard Space Flight Center |

Interview footage: NASA's Goddard Space Flight Center (OSIRIS-REx Interview Clips).

This project was tested on public NASA interview footage. NASA has not reviewed,
approved or endorsed this project, and no NASA logo or insignia is used anywhere
in it.

Place the files under `datasets/nasa/` keeping the filenames above, since the
`video_id` is derived from the filename and the eval file refers to those ids.

## Development sample

| video | source | approx. duration | licence |
|---|---|---|---|
| `sample/sample.mp4` | AI-generated speech from a script, made for this project | 3:00 | author's own |

Synthetic test material. See the "Test sample" section of the top-level README.

## Why this file exists

Evaluation numbers mean nothing without knowing what they were measured on. 70%
on clear scripted narration says very little about a noisy two-person interview.

Record the licence before adding a video. Most footage on the internet is not
yours to redistribute, which is why the files stay out of git.
