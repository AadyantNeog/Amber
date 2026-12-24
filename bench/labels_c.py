"""Set C labels: which controls on the new page would do what the old one did.

{"app/version": {case number: [positions in the new page's control list]}}. An empty list means no
single control on the page does it. Proposed by Claude from page contents, without using any
similarity score, so that they do not lean towards Amber's own rules. A person then labelled 50 of
them without seeing the proposals (sets/c-agreement.json). That found two mistakes, both controls
wrongly called gone, so the other 89 were checked again against the pictures: no more were found.
"""

LABELS: dict[str, dict[int, list[int]]] = {
    "ghost/5.105.0": {
        1: [], 4: [], 11: [],  # links inside a security notice that the new version does not show
        6: [], 9: [], 10: [], 13: [], 14: [], 16: [], 17: [],  # toolbar now appears only on selected text
        3: [], 12: [], 18: [], 19: [], 20: [],  # see UNLISTED
        5: [12], 7: [13], 8: [], 15: [], 2: [], 0: []},
    "keycloak/26.0.5": {
        14: [41], 15: [24], 16: [], 23: [68], 7: [0], 8: [32], 11: [31], 13: [17], 26: [30],
        5: [44], 17: [53], 18: [42], 19: [33], 31: [45],
        9: [35],  # corrected by the second labeller: the same help icon, whose hidden name had changed
        21: [34], 22: [46], 29: [38], 30: [36],
        0: [34], 1: [38], 4: [36], 20: [40], 24: [48], 28: [44],
        33: [21], 27: [28], 2: [30], 3: [31], 10: [19], 25: [24], 6: [30], 12: [18], 32: [22]},
    "mealie/v2.8.0": {25: [], 1: [], 12: [], 30: [], 34: [], 10: [38, 39], 24: [22, 23], 31: [24, 25]},
    "mealie/v3.10.0": {
        4: [10], 5: [8, 1], 8: [], 0: [11], 9: [10], 11: [8], 27: [12], 7: [30], 23: [29], 16: [80],
        2: [], 28: [20], 14: [16], 17: [17], 19: [18]},
    "mealie/v3.33.0": {15: [], 18: [], 21: [], 29: [], 33: [], 20: [34], 3: [59], 32: [54], 26: [], 13: [30, 31]},
    "nextcloud/29-apache": {
        8: [9], 3: [], 15: [24], 18: [], 31: [],
        28: [26],  # corrected by the second labeller: "Actions" is the button that shows "Add"
        11: [49, 50], 23: [52], 25: [49, 50], 34: [35], 27: [37],
        9: [53], 12: [65], 19: [62], 22: [51], 24: [66], 26: [64], 29: [67], 32: [47],
        1: [58], 13: [], 21: [39], 30: [45], 33: [38],
        # Pictures matched by their image files, which kept their names.
        0: [55], 2: [58], 5: [60], 6: [54], 7: [63], 10: [59], 14: [52], 17: [53],
        16: [12], 20: [11]},
    "vikunja/0.24.6": {8: [17], 25: [], 32: [41]},
    "vikunja/1.0.0": {15: [5, 0], 14: [], 19: [63], 33: [], 18: [17], 0: [], 21: [19], 30: [39], 24: [17, 18], 10: [32]},
    "vikunja/2.9.1": {
        31: [], 7: [24], 29: [23], 9: [], 34: [22],
        4: [], 5: [70], 6: [66], 16: [64], 23: [71], 26: [63], 27: [65], 28: [60],
        1: [], 2: [], 3: [], 11: [], 12: [], 13: [], 17: [], 22: [],  # date menu is now closed until opened
        20: [34]},
}

# The right control is on the page, but it is a plain element that nothing marks as clickable, so it
# never reaches the list that proposers choose from. A repair is possible for a person, not for Amber.
UNLISTED = {"ghost/5.105.0": {3, 12, 18, 19, 20}, "mealie/v3.33.0": {15}}

# Not real breaks, found when every case was tried again with long waits.
DROPPED = {
    "nextcloud/29-apache/004": "the button was only slow to appear",
    "mealie/v3.10.0/006": "that version answers this address with an error page",
    "mealie/v3.10.0/022": "that version answers this address with an error page",
    "ghost/5.105.0/005": "the two labellers disagree and nothing on the page settles it",
    # In the page's code but not on the screen before the upgrade: inside a closed menu, or a toolbar
    # parked beyond the edge. No recording could have used them. Found while checking the pictures.
    **{f"{release}/{n:03d}": "nobody could see it on the old page" for release, some in {
        "vikunja/2.9.1": (1, 2, 3, 11, 12, 13, 17, 22), "vikunja/1.0.0": (0,),
        "ghost/5.105.0": (0, 6, 9, 10, 13, 14, 16, 17), "nextcloud/29-apache": (25,)}.items() for n in some},
}
