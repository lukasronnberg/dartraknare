"""Följer en runda bild för bild: ny pil, pilar som plockas ut och tom tavla."""

import cv2
import numpy as np

from .darts import STRONG, difference, find_in_crop, is_removal, region, unexplained

SMALL = 3  # rörelse och jämförelser görs i en tredjedels upplösning
LEFT = 500  # så mycket främmande yta (pixlar) betyder att något sitter kvar
SURE = 0.6  # så säker ska spetsen vara för att en miss ska få en träffpunkt
EDGE = 15  # spetsar så här nära bildutsnittets kant kan vara avhuggna
KNOCK = 200  # så mycket av en miss måste vara nytt även om något får ha rubbats
HAND = 40000  # en så stor förändring är ingen pil


class Tracker:
    """Mata `update` med bilder. Den returnerar None eller en händelse:

    ("dart", Dart, före, efter)   en ny pil sitter i tavlan
    ("unknown", None, före, efter) något ändrades men ingen pil gick att läsa av
    ("cleared", antal, None, None) tavlan är tom igen
    """

    def __init__(self, cal, empty, still_frames=6, darts_per_turn=3):
        self.cal = cal
        self.box = region(cal)
        self.still_frames = still_frames
        self.darts_per_turn = darts_per_turn
        self.set_empty(empty)

    def set_empty(self, frame):
        self.empty = self._crop(frame)
        self.base = self.empty
        self.darts = []
        self.removing = False
        self.held = False  # sant när något oläsligt, till exempel en pil i väggen, sitter kvar
        self.trusted = False  # blir sant när första pilen godkänts, för då var tavlan tom
        self.prev = None
        self.still = 0
        self.status = "ready"
        self.impact = False  # sant i den bild där något plötsligt syns på en stilla tavla

    def _crop(self, frame):
        x0, y0, x1, y1 = self.box
        return frame[y0:y1, x0:x1].copy()

    @staticmethod
    def _small(img):
        return cv2.resize(img, None, fx=1 / SMALL, fy=1 / SMALL, interpolation=cv2.INTER_AREA)

    def _changed(self, a, b, measure=difference):
        """Förändrad yta i pixlar (full upplösning), utan brus och tunna kanter."""
        m = (measure(self._small(a), self._small(b)) > STRONG).astype(np.uint8)
        return cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)) > 0

    def _foreign(self, img):
        """Det i bilden som inte hör till den tomma tavlan, även om den rubbats lite."""
        return self._changed(self.empty, img, unexplained)

    def _clear(self, crop, had):
        count = len(self.darts)
        self.empty = self.base = crop  # följer långsamma ljusändringar
        self.darts, self.removing, self.held = [], False, False
        self.status = "ready"
        return ("cleared", count, None, None) if had else None

    def update(self, frame):
        crop = self._crop(frame)
        small = cv2.cvtColor(self._small(crop), cv2.COLOR_BGR2GRAY)
        moving = True
        if self.prev is not None:
            moved = np.count_nonzero(cv2.absdiff(small, self.prev) > 14)
            moving = moved > 12
            # En pil ändrar en liten yta. En hand eller en person ändrar mycket mer.
            self.impact = self.still >= self.still_frames and 12 < moved < 0.04 * small.size
        else:
            self.impact = False
        self.prev = small
        if moving:
            self.still = 0
            self.status = "moving"
            return None
        self.still += 1
        if self.still != self.still_frames and (self.still < self.still_frames or self.still % 15):
            return None
        return self._settled(crop)

    def _settled(self, crop):
        area = SMALL * SMALL
        full = crop.shape[0] * crop.shape[1]
        versus_empty = np.count_nonzero(self._changed(self.empty, crop)) * area
        occupied = bool(self.darts) or self.held
        if versus_empty < 400:
            return self._clear(crop, occupied)
        mask = self._changed(self.base, crop)
        changed = np.count_nonzero(mask) * area
        if changed > 0.25 * full:
            self.status = "blocked"  # någon står framför kameran
            return None
        seen = self._foreign(crop) if occupied and changed >= 400 else None
        if seen is not None and np.count_nonzero(seen) * area < LEFT:
            # Allt är urplockat, men tavlan ser lite annorlunda ut, till exempel med sifferringen på sned.
            # Vänta en stund och utgå sedan från den.
            self.status = "removing"
            return self._clear(crop, True) if self.still >= 45 else None
        if self.removing or changed < 400:
            self.status = "removing" if self.removing else "ready"
            return None
        if occupied and self._is_removal(crop, mask, seen):
            self.removing = True
            self.status = "removing"
            return None
        if len(self.darts) >= self.darts_per_turn:
            self.status = "full"
            return None
        before = self.base
        if not self.trusted and is_removal(before, crop, self.cal, self.box[:2]):
            # Tavlan var inte tom vid kalibreringen. Nu är den tommare, så utgå från den.
            self.empty = self.base = crop
            self.status = "ready"
            return None
        dart = find_in_crop(before, crop, self.cal, self.box[:2])
        if dart and dart.field == "MISS" and not self._placed(dart, before, crop):
            # Oftast en skugga, en knuffad sifferring eller en pil som sticker ut ur bilden.
            # Räkna missen direkt, men hitta inte på var den sitter.
            return self._unknown(before, crop, changed)
        if dart is None:
            # Vänta: en hand kan stå still en stund. Ge upp först efter cirka två sekunder.
            self.status = "unsure"
            if self.still < 60:
                return None
            return self._unknown(before, crop, changed)
        self.base, self.trusted = crop, True
        self.darts.append(dart)
        self.status = "ready"
        return "dart", dart, before, crop

    def _placed(self, dart, before, crop):
        """Sant om en miss är säker nog att få en träffpunkt."""
        x0, y0, x1, y1 = self.box
        x, y = dart.px
        if dart.sure < SURE or min(x - x0, x1 - x, y - y0, y1 - y) < EDGE:
            return False
        return np.count_nonzero(self._changed(before, crop, unexplained)) * SMALL * SMALL >= KNOCK

    def _unknown(self, before, crop, changed):
        self.base = crop
        # En knuffad sifferring eller en hand räknas inte som något som ska plockas ut.
        self.held = self.held or changed < HAND and np.count_nonzero(self._foreign(crop)) * SMALL * SMALL >= LEFT
        self.status = "ready"
        return "unknown", None, before, crop

    def _is_removal(self, crop, mask, seen):
        """Där bilden ändrats liknar den nu den tomma tavlan mer än den gjorde förut."""
        mask = mask & (self._foreign(self.base) | seen)  # en rubbad sifferring säger inget
        if not mask.any():
            return False
        now = difference(self._small(self.empty), self._small(crop))[mask]
        was = difference(self._small(self.empty), self._small(self.base))[mask]
        return np.count_nonzero(now < was) > 0.7 * len(now)
