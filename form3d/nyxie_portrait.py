"""Optional grey registration drawing for the Nyxie 1254-pixel plates.

Only ears, face, jewellery and collar. Drawn separately from the locks.
"""

from math import cos, pi, sin


def group(inner, transform=""):
    attr = f'transform="{transform}"' if transform else 'class="portrait"'
    return f'<g {attr} fill="white" stroke="#908e98" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">{inner}</g>'


def ear(x, y, w, h, fold=True):
    fill = '<path d="M0 0L18 19L16 8Q56 42 95 53L76 37Q138 78 185 79L161 66Q238 91 294 144L187 321Q153 309 130 277L137 300L87 250L95 274Q49 241 34 186L32 206Q6 153 0 99L10 110L-5 47L7 60Z"/>'
    if fold:
        fill += '<path d="M54 192Q13 79 27 38Q42 31 134 112M73 78Q132 160 194 175L178 158Q210 186 250 197" fill="none"/>'
        fill += '<path d="M209 209Q158 163 102 140L118 160L58 119Q73 164 102 177L62 170L99 200Q72 197 29 224L67 228L32 257Q86 255 97 232Q63 280 76 312L95 288L106 331Q112 301 138 278L135 329L162 292L160 346Q188 316 227 270L225 295Q244 260 267 219"/>'
        fill += (
            '<path fill="none" d="M59 232Q125 176 200 214M99 277Q125 226 203 223M155 285Q174 236 228 228"/>'
        )
    return group(fill, f"translate({x} {y}) scale({w} {h})")


def side_ear():
    return '<path d="M589 352L612 344L579 335L617 326L590 300L621 309Q622 201 703 78L741 142L742 124Q798 209 831 301L837 269L850 339L858 327Q874 386 846 423L860 411Q853 446 797 460L811 446Q786 462 748 462Q693 415 589 352Z"/><path fill="none" d="M637 299Q640 216 699 117Q726 176 732 266L716 238L731 283L689 235Q704 283 726 310L693 295L743 348"/><path d="M735 317Q677 282 639 249L653 281L602 272L627 304L593 301L621 319L584 332L631 344L585 371L627 368L607 407L651 378L654 432L681 402Q696 449 747 471L725 432L750 444L731 408L754 418L724 380L747 380L728 352L752 362Z"/><path fill="none" d="M610 365Q679 305 723 352M666 384Q684 353 719 366"/>'


def eye(x, y, sx=1, sy=1):
    lines = '<path fill="#83808d" stroke="none" d="M-95 -23L-67 -20L-84 -33L-57 -24Q-12 -56 44 -29L72 -7Q5 -53 -62 -10L-47 12Q-68 -1 -95 -23Z"/><path d="M-64 -13Q-7 -52 57 -21Q42 24 18 27L-27 31Q-46 26 -64 -13Z" fill="#fff"/><path d="M-15 -31C-31 -18 -22 27 -1 30L21 26C39 16 40 -14 27 -29Q12 -35 -15 -31Z" fill="#f1edf6"/><ellipse cx="6" cy="-3" rx="10" ry="17" fill="#d7d3df"/><circle cx="-6" cy="-14" r="10" stroke="none"/><circle cx="16" cy="13" r="5" stroke="none"/><path fill="none" d="M-40 -39Q2 -64 41 -37M-46 18L-28 29L43 26M-26 30L-36 37M-55 -104Q-10 -126 64 -103"/>'
    return group(lines, f"translate({x} {y}) scale({sx} {sy})")


def face(vid):
    if vid == "F":
        return (
            '<path d="M345 666C335 912 428 1017 627 1089Q638 1092 654 1084C839 1002 918 954 923 662Q850 458 626 469Q434 460 345 666Z"/>'
            + eye(498, 839, 1.06, 1.08)
            + eye(764, 831, -1.05, 1.07)
            + '<path fill="none" d="M624 912L621 919M588 973Q610 986 631 980M641 980Q662 983 679 970"/>'
        )
    if vid == "Q":
        return (
            '<path d="M502 690C515 928 614 1025 824 1073Q860 1089 879 1061Q934 1000 960 939L978 869L968 850Q988 808 990 732C996 527 573 362 502 690Z"/>'
            + eye(719, 823, 1.2, 1.16)
            + eye(926, 801, -0.66, 1.12)
            + '<path d="M911 874L921 882L915 899M822 952Q845 966 873 960M883 961L906 950" fill="none"/>'
        )
    if vid == "S":
        return '<path d="M405 477C400 579 346 625 346 693Q339 763 264 805Q250 814 272 838L287 867L290 893L303 902L298 916Q323 940 325 991Q325 1016 360 1009Q465 989 563 982Q649 970 703 837C807 616 522 371 405 477Z"/><path d="M299 904L329 901L350 894M356 713Q403 676 498 705M342 644Q417 583 474 619" fill="none"/><path d="M371 708Q394 790 426 776L480 707Z"/><path d="M380 702Q373 764 399 778Q423 760 419 708Z" fill="#f1edf6"/><path fill="#83808d" stroke="none" d="M357 705Q420 694 506 689L492 701L522 700Q493 713 453 756L477 712Z"/><ellipse cx="391" cy="733" rx="5" ry="15"/><path d="M634 727Q684 678 710 741Q731 783 667 848L648 853"/><path fill="none" d="M654 750Q686 708 697 756Q702 777 668 797"/>'
    return ""


def jewel(cx, cy, sx):
    moon = '<path fill="#f9f7ef" d="M37 -43A59 59 0 1 0 53 24C25 68 -21 42 -24 1C-26 -31 3 -58 37 -43Z"/>'
    pieces = [group(moon, f"translate({cx} {cy}) scale({sx} 1)")]
    for i in range(10):
        ypos = cy + 64 + 22 * i
        pieces.append(f'<circle cx="{cx}" cy="{ypos}" r="6.5" fill="#f6f3eb"/>')
    for y, n, r in ((cy + 127, 5, 27), (cy + 223, 5, 28), (cy + 292, 4, 21)):
        pts = []
        for i in range(2 * n):
            theta = pi * i / n - pi / 2
            radius = r if i % 2 == 0 else r * 0.39
            pts.append(
                f"{cx + cos(theta) * radius * abs(sx):.1f},{y + sin(theta) * radius * (1.74 if n == 4 else 1):.1f}"
            )
        poly = " ".join(pts)
        pieces.append(f'<polygon fill="#fcfaf6" points="{poly}"/>')
    return "".join(pieces)


def collar(vid):
    if vid == "S":
        return '<path d="M497 884L500 1120L725 1060L695 920Z"/><path d="M388 1249L467 1184L497 1102L728 1055L805 1244M472 1222Q626 1081 767 1156M466 1236Q626 1103 777 1169M534 1241Q661 1122 767 1240"/>'
    shift = {"F": 0, "Q": 25, "B": -7, "H": -12}[vid]
    path = '<path d="M537 871L542 1087Q552 1127 497 1168Q447 1201 357 1218Q303 1224 268 1270L1016 1270Q991 1217 933 1215Q819 1192 774 1166Q722 1140 728 1081L729 865Z"/>'
    for i in range(8):
        x = 513 + 31 * i
        y = 1106 - (i - 3.5) ** 2
        path += f'<path d="M{x} {y + 19}q-6 -53 31 0" fill="white"/>'
    path += '<path d="M447 1184Q498 1164 510 1108Q630 1141 757 1107Q775 1161 819 1185Q658 1266 447 1184Z"/><path d="M465 1172Q650 1252 802 1174M440 1187Q498 1200 518 1255M831 1189Q787 1198 764 1254" fill="none"/>'
    if vid in ("F", "Q"):
        path += '<path d="M546 1254L601 1157L623 1150L647 1154L706 1254M580 1176Q546 1242 541 1254M674 1180L714 1252"/><path d="M573 1227L616 1237L628 1203L645 1235L688 1224L665 1244L668 1254L591 1254Z"/>'
    return group(path, f"translate({shift} 0)")


def portrait(vid):
    far, near = "", ""
    if vid in ("F", "B"):
        x, y = (122, 228) if vid == "F" else (165, 210)
        far = ear(x, y, 1, 1, vid == "F") + ear(1256 - x, y - 8, -1, 1, vid == "F")
    elif vid == "Q":
        far = ear(1074, 197, -0.88, 1.06)
        near = ear(223, 157, 1.06, 1.15)
    elif vid == "H":
        far = ear(1004, 184, -0.88, 1.1, False)
        near = ear(315, 174, 0.99, 1.05)
    elif vid == "S":
        near = side_ear()
    if vid != "B":
        near += jewel(
            *{"F": (914, 602, 1.0), "Q": (1021, 585, 0.50), "S": (591, 516, 1.03), "H": (306, 581, 0.80)}[
                vid
            ]
        )
    return tuple(group(body) if body else "" for body in [collar(vid) + far, face(vid), near])
