# Footage

The repository holds no video. Smaller copies of every source we can share are on [Hugging Face](https://huggingface.co/datasets/MERQA-bench/footage). They cover about five in six questions, and all but one of the hard set's conversations. The police records are [on their own](https://huggingface.co/datasets/MERQA-bench/police-records), with a content warning. AgentVidBench, AGH, CHAD, the Chicago recordings, MINERVA, the three US police videos and WILDTRACK aren't there, and have to come from their publishers, under their terms.

## Sources

**Fetch**: *yes* means `merqa fetch` can download it. *By hand* means you must get it yourself and put it at the path in `clips.json`.

| Source | Hours used | Licence as we understand it | Fetch |
|---|---|---|---|
| [HoloAssist](https://holoassist.github.io) | 125 | CDLA-Permissive-2.0 | Yes, but as one 184 GB archive |
| [EgoLife](https://huggingface.co/datasets/lmms-lab/EgoLife) | 114 | MIT on its download page, [S-Lab License 1.0](https://github.com/EvolvingLMMs-Lab/EgoLife/blob/main/LICENSE) (non-commercial, sharing allowed) in its code repository. We follow the stricter | `merqa pack` downloads the pieces and joins them |
| [MultiSensor-Home](https://huggingface.co/datasets/thanhhff/MultiSensor-Home1) | 94 | CC BY 4.0 | Yes |
| [MF2](https://huggingface.co/datasets/sardinelab/MF2-movie-facts-and-fibs) films | 78 | **Unclear:** CC BY-NC-SA 4.0 or CC BY 4.0. We follow the stricter | Yes |
| [MEVA](https://mevadata.org/), ground cameras | 64 | CC BY 4.0 | Yes |
| [MEVID](https://github.com/Kitware/MEVID), check-in photos of MEVA's actors | None. It uses MEVA's | CC BY 4.0. The actors signed consent forms. See [Matching people](#matching-people) | Yes, from our page on Hugging Face. One short film of the photos we use, `MEVID/photos.mp4` |
| MEVA, drones | 5 | CC BY 4.0 | Yes, from an archive |
| [Camera faults](#camera-faults), made by us from MEVA | 24 | CC BY 4.0 | Yes, from our page on Hugging Face |
| [L2D](https://huggingface.co/datasets/yaak-ai/L2D) | 42 | Apache 2.0 | Yes |
| [HD-EPIC](https://hd-epic.github.io/site) | 41 | CC BY-NC 4.0 | Yes |
| [MINERVA](https://github.com/google-deepmind/neptune) | 34 | Questions CC BY 4.0. Videos belong to their uploaders on YouTube | By hand |
| [NOTSOFAR-1](https://huggingface.co/datasets/microsoft/NOTSOFAR) | 29 | CC BY 4.0 | Yes |
| [Out the Window](https://github.com/stresearch/otw) | 12 | CC BY 4.0 | By hand |
| [KABR](https://huggingface.co/datasets/imageomics/KABR-mini-scene-raw-videos) | 11 | CC0 | Yes |
| [MOT17](https://motchallenge.net/data/MOT17/) and [MOT20](https://motchallenge.net/data/MOT20/), crowds | 0.1 | CC BY-NC-SA 3.0. We leave out two clips that came from elsewhere, MOT17-02 and MOT17-05 | By hand. They come as pictures, and `merqa/build/mot.py --videos` makes them into videos |
| [Street Scene](https://zenodo.org/records/10870472), one street from an upstairs window | 3.8 | CC BY-SA 4.0 | By hand. It comes as pictures, and `merqa/build/streetscene.py --videos` makes them into videos |
| [Office monitoring](https://homepages.inf.ed.ac.uk/rbf/OFFICEDATA/), University of Edinburgh: 20 days in four people's offices | 143.9 | CC BY-NC-SA 3.0. **Our converted copies are under it too.** The people in it agreed to be recorded | By hand. It comes as pictures, and `merqa/build/edinburgh.py --office` makes them into videos. See [below](#edinburgh) |
| [Ceilidh](https://homepages.inf.ed.ac.uk/rbf/CEILIDHDATA/), University of Edinburgh: 16 dances from above | 0.3 | CC BY-NC-SA 3.0. **Our converted copies are under it too** | By hand. Unpack `alldata.tar`, and `merqa/build/edinburgh.py --ceilidh` makes it into videos |
| Seven city walks and four drives from [Wikimedia Commons](https://commons.wikimedia.org/): POPtravel (Bamberg, Bangkok, Berlin, Düsseldorf, Gdańsk, Toledo, Zielona Góra), Relaxing Roads 4K (Kraków), smaug4242 (Croatia to Slovenia), Renato Lozinšek (Ljubljana) and brownpau (Virginia) | 9.9 | CC BY 3.0. Commons' reviewers confirmed each licence | By hand, from each clip's `page`. Kraków and Zielona Góra are Commons' own 1080p copies |
| 36 videos from [Wikimedia Commons](https://commons.wikimedia.org/): railway stations, a yard, trains and trams, a canal lock, a road race, a parade, a night-time crowd, a sports hall, a garden camera, four short clips from cameras at homes and a junction, sailing ships, a vehicle fire filmed from a helmet, a city walk, and nine drives and rides | 16.3 | CC BY 3.0, and CC BY 4.0 for `ride-elevated`. Commons' reviewers confirmed each licence. `CITATIONS.md` names the authors | By hand, from each clip's `page`. Fifteen are Commons' own 720p or 1080p copies |
| 38 more videos from [Wikimedia Commons](https://commons.wikimedia.org/), most of them filmed by the people who uploaded them: protests and parades, trams, trolleybuses, goods trains, a cave railway and a train going aboard a ship, a building site, locks, workshops, a beehive, a sugar cane field, a judo hall, drives and three long city walks | 12.8 | Each video's own licence, in its entry: mostly CC BY-SA 4.0, the rest CC BY-SA 3.0, CC BY 3.0 or CC0. **The share-alike videos, and our converted copies of them, stay under that same licence.** `CITATIONS.md` names the authors | By hand, from each clip's `page`. 21 are Commons' own smaller copies |
| [Pedestrian Dynamics Data Archive](https://ped.fz-juelich.de/da/doku.php), Forschungszentrum Jülich: queues, entrances, a mock railway platform and passages, filmed indoors from above | 3.6 | CC BY 4.0. **The crowds are staged:** volunteers taking part in experiments, in coloured hats. So the questions about crowding and safety say what can be seen, and don't measure real danger | By hand, from each clip's `page`, which has the archives of videos. `member` is the file's name there; ours are renamed. We use 67 of the videos |
| [MNNIT shoplifting](https://data.mendeley.com/datasets/r3yjf35hzr/1), people at a table of goods in an office | 0.4 | CC BY 4.0 | By hand. The authors' page no longer has the files, so our copy came from a re-upload on Kaggle. `merqa/build/mnnit.py --clips` joins the overlapping clips and renames them |
| [Stanford Drone Dataset](https://cvgl.stanford.edu/projects/uav_data/): paths, squares and roundabouts on a university campus, filmed from straight above | 1.2 | CC BY-NC-SA 3.0. The questions about near misses say only that two people passed the same spot within a second; they don't say who was at fault | By hand. It's one 71 GB zip, also on [Academic Torrents](https://academictorrents.com/details/01f95ea32e160e6c251ea55a87bd5a24b23cb03d). `member` is the file's name there; ours are renamed |
| [Safe and Unsafe Behaviours](https://data.mendeley.com/datasets/xjmtb22pff/1), two cameras in a factory | 0.4 | CC BY 4.0 | By hand. We use 167 of its 691 clips. The publisher's file names say what each clip shows, so ours are renamed. The `sha256` of each clip matches the publisher's file |
| [CAUCAFall](https://data.mendeley.com/datasets/7w7fccy7ky/4), acted falls in one room | 0.3 | CC BY 4.0 | By hand, renamed in the same way |
| [GMDCSA-24](https://zenodo.org/records/12921216), acted falls in four homes | 0.4 | CC BY 4.0 | By hand, renamed in the same way |
| [Okutama-Action](https://github.com/miquelmarti/Okutama-Action) | 0.7 | CC BY-NC-SA 3.0 | By hand |
| [ReVA](https://huggingface.co/datasets/ReVA-Benchmark/ReVA), its own drone footage | 1.8 | Apache 2.0 | Yes |
| [STARSS23](https://zenodo.org/records/23735039) | 11 | MIT-style | Yes |
| [AgentVidBench](https://huggingface.co/datasets/agentvidbench/agentvidbench) | 9 | Differs by video, recorded for each clip | Yes |
| [PIE](https://github.com/aras62/PIE) | 8 | MIT, which [its site](https://data.nvision2.eecs.yorku.ca/PIE_dataset/) says covers the videos too | Yes |
| Chicago body-worn, from [BWC-VideoText-359](https://huggingface.co/datasets/BodyCam-VQA/BWC-VideoText-359) | 6 | Published by Chicago's police oversight office (COPA) and subject to its disclosure policies. The dataset asks that it isn't used to identify people | Yes |
| [Toulouse Campus](https://zenodo.org/records/3697806) | 3 | CC BY 4.0 | Yes |
| [RoundaboutHD](https://researchdata.bath.ac.uk/1574/) | 0.7 | MIT, given on its page for the archive that holds the videos, though labelled "Software" | By hand |
| Police records, 12 recordings released by agencies in California and Florida and kept on [Wikimedia Commons](https://commons.wikimedia.org/wiki/Template:PD-CAGov) | 4.5 | Public domain, as marked by Wikimedia Commons ([California](https://commons.wikimedia.org/wiki/Template:PD-CAGov), [Florida](https://commons.wikimedia.org/wiki/Template:PD-FLGov)). **Some of it is violent.** See [Police records](#police-records) | Yes, from [their own page](https://huggingface.co/datasets/MERQA-bench/police-records) |
| Three US police videos, from [PoliceActivity](https://www.youtube.com/@PoliceActivity) ([house](https://www.youtube.com/watch?v=_iZYP7FtG8Y), [chase](https://www.youtube.com/watch?v=A6xOSg604Aw)) and [Body Cam Edition](https://www.youtube.com/@BodycamEdition) ([airport](https://www.youtube.com/watch?v=2OJ0czveMMY)) | 0.5 | They belong to their uploaders on YouTube | By hand. Save them as `police/bc1.mp4`, `police/bc2.mp4` and `police/airport_arrest.mp4` |
| [CHAD](https://github.com/TeCSAR-UNCC/CHAD) | 0.4 | Apache 2.0 on the repository. Not stated separately for the video | By hand |
| [CHIRLA](https://huggingface.co/datasets/bdager/CHIRLA), seven cameras in a university office | 4.3 | CC BY 4.0. Its makers rule out surveillance, and identifying real people without their consent | By hand |
| [Astoria webcam](https://archive.org/details/july-23-2022-24-hour-webcam-stream-astoria-queens-nyc), a street in New York on three days | 1.7 | CC BY-NC-SA 4.0 | By hand. Each day is one file of 24 hours. `merqa/build/astoria.py` says how to cut out the parts we use |
| [CoMind](https://comind.ethz.ch/), pairs of people cooking, seen by two fixed cameras | 25 | CC BY 4.0. The people filmed agreed to non-profit public research | Yes |
| [FIgLib](https://www.hpwren.ucsd.edu/FIgLib/), 26 time-lapse recordings from HPWREN's cameras on hilltops in southern California, 18 of them with a wildfire | 0.4 | CC BY-NC 4.0. Its makers ask for credit, and say that the pictures aren't meant for making decisions and mustn't be used to monitor, track or identify people | By hand. It comes as pictures, one a minute. `merqa/build/figlib.py` makes them into videos and shows each for one second, so a second of video is a minute of real time |
| [R2PPE](https://zenodo.org/records/13851664), a hospital's trauma room seen from above while staff practise with and without protective clothing | 0.9 | CC BY-NC 4.0 | By hand. We use nine of its recordings, and renamed them because their names say what people wear |
| [MmodalFire](https://doi.org/10.6084/m9.figshare.28804448), small fires, smoke, dry ice and mist in a test room | 3.5 | CC BY 4.0 | By hand. We cut 13 parts from its long recordings |
| Three videos from [Wikimedia Commons](https://commons.wikimedia.org/): a fire alarm in a shopping centre, a fire drill, and fire engines called out by an alarm | 0.1 | CC BY 3.0, and CC BY 4.0 for the drill | By hand |
| **Synthetic:** alarms, sirens, breaking glass, shouts and gunshots that we added to 27 ordinary recordings. None of it really happened there. The backgrounds are city walks, trams, a station and a yard from Wikimedia Commons, and kitchens from CoMind. The added sounds are from [FSD50K](https://zenodo.org/records/4060432) and the [Gunshot/Gunfire Audio Dataset](https://zenodo.org/records/7004819) | 10.8 | Backgrounds CC BY 3.0 and CC BY 4.0. Sounds CC0, CC BY 3.0 and CC BY 4.0. `data/written/mixed_sounds-recipe.json` credits each one | By hand. `merqa/build/mixed_sounds.py` makes them from that file, which also gives each sound's time and loudness |
| [BDD-X](https://github.com/JinkyuKimUCB/BDD-X-dataset), over [BDD100K](http://bdd-data.berkeley.edu/) videos | 0.8 | UC Berkeley's: free to use, change and share for education, research and not-for-profit purposes, if its notices go with every copy | By hand |
| [WILDTRACK](https://www.epfl.ch/labs/cvlab/data/data-wildtrack/) | 0.1 | **Unclear:** none stated; free to download, please cite. We use two-minute pieces from four of its cameras | By hand |
| [AGH parking](https://qoe.agh.edu.pl/parking-database) | 0.1 | Free to the research community, please cite. Re-hosting not mentioned | By hand |

This table is our reading, not legal advice. Check the publisher's terms before you use or share footage. Some of it shows real incidents, including police use of force.

If you're in some of this footage, or hold rights in it, and want it removed, write privately to bernandocribbenza@gmail.com.

## Made-up logs

Some MEVA questions come with a log: badges shown at a door, a door sensor, door alarms, a people counter or a till. **No such logs exist for this footage. We made them all.** The badges, alarms and sales are invented. Badges are numbers, such as Badge 14, and stand for nobody.

- **What really happened** is in `data/written/log-facts.json`: 99 door openings in 40 five-minute recordings, with how many people went in and out, and 25 customers at a café counter in four. Claude compared every quarter second of the door recordings with a picture of the doors shut, and looked at stills of every stretch where anything moved. An AI model of the same family then answered 33 of the questions and alerts blind. It was right about two things we had wrong, which we corrected. Nobody has watched the footage at full speed.
- **A door standing slightly ajar counts as open.** A few openings nearly shut and then didn't, or opened again within a second. No question turns on those.
- **The logs fit those facts, except where we put a mistake in**: a missing badge, a badge with nobody behind it, a false alarm, a wrong number or the wrong door. Only the answer says which rows these are.
- **Times are up to 2 seconds out**, and the log says so. In some questions the whole clock is wrong by up to 3 minutes. The log says that too, but not by how much.

`python -m merqa.build.logs` makes the logs and their questions, always the same ones. Run it before `merqa.build.meva` and `merqa.build.alerts` if the facts change.

## Edinburgh

**Offices.** There's about one picture a second, and each is named with the time it was taken. Our videos have one for every second of the day, so a second of video is a second of real time, and a clip's `start_utc` gives the rest. About one second in ten has no picture, and the one before is held. Once it's held for a minute. Longer breaks, on 20 and 29 April, start a new video. We left out six stray pictures at the end of 19 February. The publisher's own videos leave the gaps out, so times in those are different.

The names don't say which time zone they're in. We took them as the time on the wall in Edinburgh, which was an hour ahead of UTC in April.

The falls look acted. Don't use the footage to work out who anyone is or how they work.

**Ceilidh.** The pictures come unevenly, about 4.5 a second. Each file keeps the time it was saved, in whole seconds, and that agrees with the clock in the picture. We spread the pictures from each second evenly over it, so times can be out by about 0.2 seconds. Our videos play at the dance's real speed. The publisher's play about twice as fast. The clock in the picture shows a date in 1970, which is wrong.

## Matching people

Some questions give a photo of one of MEVA's actors, and ask when, where or whether they appear. Others give up to five people to watch for.

**What the actors agreed to.** [MEVA's paper](https://arxiv.org/abs/2012.00914) says that the consent documents covered "what types of data would be collected, how the data will be released and may be used", and came with a sample CC BY 4.0 licence. All the actors signed them, under an ethics board's oversight. The check-in photos were taken each day so that people could be matched between cameras. Neither MEVA nor MEVID mentions face recognition by name.

**Don't use this set to find out who anyone is.** It's for testing whether a system can tell that two pictures show the same person. We give no names and none of MEVID's numbers, and we've covered the number cards that people hold.

**This tests matching people, not only faces.** Faces are often small or turned away, so build, hair, clothes and what somebody carries matter too. Each answer's `provenance` has one value for each appearance, so that results can be split:

| Field | Meaning |
|---|---|
| `match` | `same clothes` as in the photo, `other clothes, face clear` (at least 24 pixels high), or `other clothes, face small or hidden` |
| `days_apart` | Days between the photo and the footage |
| `person_px`, `face_px` | The tallest that the person and their face were measured, in pixels, in the 1280-pixel copies. A `face_px` of 0 means that no face was found |

For the few questions that describe somebody in one recording instead of giving a photo, these compare the two recordings.

**How the answers were made.** MEVID labels only some appearances, so its labels weren't taken as proof. An AI model looked through pictures of everybody found in each recording searched, and compared them with the photos. The position loggers that the actors carried were used to catch mistakes. People who could be mistaken for somebody else were left out, and so were recordings where we couldn't be sure.

**A second check.** Another copy of the model answered every question and alert without seeing our answers. It was from the same model family, so the two can share mistakes, and this isn't a human check. It used two public face models to rank whom to look at, and made every final call by eye. We settled each difference from the footage and the position logs. Visits on which somebody is only seen from behind are now optional, as are the few that stayed in doubt. Recordings where somebody might be there but couldn't be recognised aren't searched, so a "no" or "never" is only about the recordings listed. They were also searched a second time for people whom the detector had missed.

## Police records

**Warning: this footage shows real people in distress. Officers use force, and one man dies.** The explorer shows a warning before each clip that needs one, and no still from it.

The footage has [its own page on Hugging Face](https://huggingface.co/datasets/MERQA-bench/police-records), apart from the rest. It needs no login, and `merqa fetch` can download it too:

```bash
merqa fetch --questions data/candidates/policefile --media standard
```

Those files are already the standard edition, so don't convert them again.

Each file was recorded and released by a California or Florida police agency. `data/written/policefile-files.json` gives the agency, where it released the file, the licence tag, the revision of the Commons page, the SHA-1 and the date we checked. We turned down copies from news outlets and video channels, and anything with their marks on it.

The questions name nobody, and don't ask who was in the right. Don't use the recordings to identify anyone.

**Names are removed as far as we could find them.** Names, badge numbers, birth dates, records read over the radio and addresses are silenced. Captions, title cards, officers' name tags, a traffic ticket and the cameras' serial numbers are covered. That goes for officers too. Times don't change. `data/written/policefile-removed.json` says when and where, but not what was there. We searched with two speech recognition models and with text recognition, then searched the finished files again. No person has listened to them, so some names may be left.

**The recordings can still identify people.** Most faces aren't blurred and voices aren't changed. Number plates, houses and street signs can be seen. The agencies' own releases, and the pages we link to, do name people.

To make the files yourself, use `python -m merqa.build.policefile --root policefile`. It downloads the agencies' versions from Wikimedia Commons, checks them, cuts them up and removes the same parts. Don't share the files in its `whole` folder, as they still have the names. Encoding again gives different checksums from the copies on Hugging Face.

We left some parts out: title cards, studio pieces and phone calls to the police; a shooting and the first aid after it; a search of somebody's clothing; names with birth dates read out over the radio; and music on a car radio.

| Clips | What happens | An outside model may refuse it |
|---|---|---|
| `park-body-1` to `-3` | Officers hold a man down, he stops breathing, and they give first aid. He died | Yes, very likely |
| `store-body-1` to `-3`, `store-dash-1`, `store-dash-2` | Officers point guns, force men to the ground and use a police dog | Possibly |
| `night-dash`, `night-body-1`, `night-body-2` | A stun gun is used and a car window broken. People scream | Possibly |
| `platform-body-1` to `-3` | A frightened driver is questioned. She was shot soon afterwards, which we left out | Possibly |
| `stop-body-1` to `-3` | A man is handcuffed, searched and let go. There's talk of drugs | Unlikely |
| `kerb-body`, `kerb-dash` | An argument over a traffic ticket | No |
| `visit-body` | An argument over a dog that's taken away | No |
| `centre-dash`, `witness-body` | A car park near a protest, and an interview with a cleaner | No |

## Camera faults

Products for watching cameras claim to notice when one is covered, moved, blurred or frozen. We found no open footage of that over many cameras, so we made some. **The footage is real, and the faults are ours.** They were put into MEVA's recordings by program.

- **Kinds:** something over the lens, all or part of it; paint, dirt or water on it; a knock or a slow turn; out of focus; frozen; jerky; black or no signal; far too bright; upside down or back to front; two cameras' pictures swapped; and a clock in the picture that's wrong. Some are obvious and some slight.
- **Amount:** seven groups of cameras, each over half an hour to an hour. Two groups are the same hour with different faults, and a third has part of another hour again, with a clock drawn in the picture. No question covers two copies of the same recording.
- **Files:** 288 recordings of five minutes. 158 have a fault, or a part of one. The other 130 went through the same program without one, so a new file is no sign of a fault. The rest of each group is MEVA's own footage.
- **Real faults:** MEVA had two, a camera steered to a new view and one that turns green for ten seconds. Questions use both.
- **Limits:** the faults are drawn, not filmed. A frozen or black picture needs less data than a moving one. We filled those files up to an ordinary size, but the video stream inside still gives it away. MEVA also has the same recordings without the faults. A system mustn't use either.

```bash
merqa fetch --questions data/candidates/camera_health --media media
```

This gets our files, and the MEVA recordings beside them as MEVA published them. Ours are already the standard edition, so don't convert them again. `python -m merqa.build.camera_health_footage` makes the files from MEVA's recordings, but encoding again gives different checksums.

[camera_health-faults.json](../data/written/camera_health-faults.json) lists the faults, and [camera_health-files.json](../data/written/camera_health-files.json) has the exact recipe of every file. **Both are answers**, so don't give them to a system. Credit MEVA for the footage, and say that it was changed.

## Downloading

```bash
merqa fetch --questions data/candidates/kabr --media media --dry-run   # see how much first
merqa fetch --questions data/candidates/kabr --media media
```

All footage together is about 0.9 TB, so start with one source. Files already there with the right size are skipped. Add `--deep` to check hashes too. Only HD-EPIC, the police records, the camera faults and MEVID's photos have them so far.

Without those copies, about a quarter of the questions can't be used with `merqa fetch` alone: those from sources marked *by hand*, those from EgoLife, and all the `haystack` ones, which mix in some by-hand sources. The hard set's mix needs nearly every source.

### The hard set's mix

Each hard conversation searches 541 to 810 hours from 21 or 22 datasets. That's 8,300 to 10,000 recordings, or about 5,400 for the six about MultiSensor-Home. The answers are in one dataset, and the others are there to be searched and ruled out. MEVA holds the answers to 25 conversations, EgoLife to 15, CHIRLA, HD-EPIC, MultiSensor-Home and the Wikimedia Commons walks and drives to six each, CoMind to five, NOTSOFAR-1, RoundaboutHD and Toulouse Campus to four each, HoloAssist and the Edinburgh offices to three each, L2D to two, and Jülich's crowd experiments, a building site from Wikimedia Commons and the police recordings to one each. The walks and drives, the offices, the crowds, the building site and the police recordings are only in the mixes for conversations about them. Footage from after the moment the question is asked is left out.

- **Left out because we can't share the footage:** AgentVidBench, AGH, CHAD, the Chicago recordings, MINERVA, the police videos and WILDTRACK.
- **Left out because it could hold another right answer:** MEVA's drones, which filmed the same place on some of the same days. Outside MEVA and EgoLife, a conversation is about one session, person, kitchen, walk, drive or group of meetings, and all the source's other recordings are left out of its mix. They often show the same places and the same people.
- **Checked for other right answers:** for each conversation, we searched the added datasets' labels, captions, transcripts and narrations, and our own questions about them, for its people, clothes, objects and places (suitcases, coaches, ski jackets, shawls, grapes, guitars, vases and so on). The closest were a denim jacket and a striped shawl in CHIRLA, suitcases and silver cars in Out the Window, and grapes in HD-EPIC. For the five smaller datasets they were blender cups in HD-EPIC, people touching their smart glasses in EgoLife, silver hatchbacks in the Astoria webcam, and red dump trucks and a red sports car in ReVA. None fits a whole question. Things that nobody labelled could have been missed, as we didn't watch all of it.
- **Made-up dates:** in these mixes, the datasets that aren't being asked about have dates and times that **we made up**. They put the footage on the days asked about, so it can't be skipped by date. Most of it was published with no date. The footage that holds the answers keeps its own dates if it has any. Many were published with none, such as CHIRLA, CoMind, HoloAssist and the walks, so there it gets made-up ones too, in the same way as the rest. Recordings stay in the order they were numbered in, but the gaps between them mean nothing.
    - They're in `data/sources/hard/dates.json`, and they only count inside these mixes. `clips.json` still has the published ones.
    - Recordings made together stay in step, and one camera's recordings stay in order without overlapping. Outdoor footage is in daylight, or at night if it looks dark. Nothing is from after the moment the question is asked.
    - Between 68% and 82% of the added hours are on the days asked about in the MEVA mixes, 81% or more in the EgoLife ones, 94% or more in the HD-EPIC ones, and 83% to 88% in the others. The rest is on the days before, because one camera can't film that much in a day.
    - The questions over these mixes also say that everything asked about happened at one site, on one walk or drive, at one company's meetings, or to the six people in EgoLife or around them, so that a stranger filmed elsewhere on the "same day" can't be a second right answer.
    - **What still gives footage away:** file paths, camera names, dates and logos in the picture, and the published dates in `clips.json` where other questions use the same clips. MEVA's recordings are also nearly all five minutes long and start on five-minute marks, which about 37% of the added hours in its mixes don't. Your system mustn't use any of these to skip footage.

## Watching part of a recording

```
python3 -m merqa.cli clip starss-room23-mix001 0:07 0:15 --questions data/candidates --media footage
```

This copies the piece into a small file, without encoding the picture again, so it takes a few seconds at most. Times are from the start of the clip, in seconds or as `2:14.9`. A piece can only start where the video has a complete picture, so there may be a few seconds extra in front. It prints which seconds of the new file you asked for.

## The standard edition

Scores should be made with the **standard edition** of the footage, so that systems are compared on the same pictures. A run on the original files should say so.

- Longest side at most 1,280 pixels, at most 30 frames a second. Nothing is enlarged.
- AV1 video, with the original sound where the format allows.
- Files that wouldn't get smaller are left as they are.

```bash
merqa convert --questions data/candidates --media media --out standard     # one file for each original
merqa pack data/sources/egolife/pack.json --media media --out standard     # EgoLife only: join its half-minute pieces
merqa join --questions data/candidates --media standard --out packed       # optional: far fewer files, up to an hour each
```

- Each command carries on where it stopped if you run it again. Converting everything takes days.
- `merqa convert --h264` is for software that can't read AV1. The files are larger. The `decord` 0.6.0 library is one that can't; OpenCV, PyAV and ffmpeg can.
- None of this changes clip times, so questions and answers stay the same.
- Always give `merqa export` the folder you end up with, using `--media`. Converting renames some files, and joining moves clips into shared ones.

The standard edition is still being made and checked. Some questions that depend on fine detail may turn out not to be answerable at this size, and will be fixed or dropped.
