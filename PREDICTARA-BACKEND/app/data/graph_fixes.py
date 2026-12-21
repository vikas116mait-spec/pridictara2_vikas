"""
Corrections to cross-chapter links in the Class 6 Mathematics graph.

The graph's concept ids were renumbered after its cross-chapter links were written, so many links named the wrong
topics: "Multiplication is needed for Area = Length x Breadth" pointed from "Kaprekar routine" to "Perimeter of
composite figures". Each fix below follows the link's own name. The JSON file carries the corrected links; at
startup, databases seeded before the fix are repaired too, unless a teacher has since edited the link.

Each entry: (old source -> target, new source -> target, new relation or None to keep it).
"related_to" marks links that are a helpful connection, not something to learn first.
"""

EDGE_FIXES = [
    ("PRM-13 -> FRC-11", "PRM-06 -> FRC-17", None),       # LCM before adding unlike fractions
    ("PRM-13 -> FRC-12", "PRM-06 -> FRC-18", None),       # LCM before subtracting unlike fractions
    ("PRM-12 -> FRC-06", "PRM-04 -> FRC-11", None),       # HCF before simplest form
    ("PRM-08 -> FRC-05", "PRM-03 -> FRC-09", None),       # common factors support equivalent fractions
    ("PRM-01 -> FRC-05", "PRM-02 -> FRC-10", None),       # multiples support scaling fractions
    ("LIN-02 -> CON-01", "LIN-02 -> CON-03", None),       # line segments before constructing one of given length
    ("LIN-05 -> CON-03", "LIN-09 -> CON-15", None),       # angle vertex and arms before constructing angles
    ("LIN-08 -> CON-02", "LIN-08 -> CON-13", None),       # perpendicular lines before the perpendicular bisector
    ("LIN-06 -> CON-04", "LIN-12 -> CON-14", None),       # comparing angles supports the angle bisector
    ("LIN-01 -> PER-01", "LIN-02 -> PER-01", None),       # boundary segments before perimeter
    ("LIN-07 -> PER-06", "LIN-13 -> PER-10", None),       # right angles support rectangle area
    ("PAT-24 -> SYM-04", "PAT-24 -> SYM-12", None),       # sequence rules and orders of rotational symmetry
    ("PAT-08 -> PER-07", "PAT-08 -> PER-11", None),       # square numbers and the area of a square
    ("NUM-06 -> PER-06", "G5-NUM-02 -> PER-10", None),    # multiplication before Area = Length x Breadth
    ("NUM-04 -> DAT-05", "NUM-11 -> DAT-10", None),       # estimating large numbers supports bar graph scales
    ("DAT-05 -> FRC-02", "DAT-11 -> FRC-02", "related_to"),
    ("FRC-04 -> INT-04", "FRC-08 -> INT-05", None),       # fraction number line and integer number line
    ("FRC-07 -> INT-05", "FRC-12 -> INT-07", "related_to"),
    ("FRC-10 -> INT-06", "FRC-08 -> INT-12", "related_to"),
    ("CON-02 -> SYM-03", "CON-13 -> SYM-03", None),       # perpendicular bisector and the mirror line
    ("G5-NUM-02 -> FRC-05", "G5-NUM-02 -> FRC-10", None),  # tables before equivalent fractions by scaling
    ("G5-NUM-03 -> PRM-02", "G5-NUM-03 -> PRM-17", None),  # division before divisibility rules
    ("G5-DAT-01 -> DAT-01", "G5-DAT-01 -> DAT-04", None),  # simple pictographs before pictographs
    ("G4-NUM-01 -> NUM-04", "G4-NUM-01 -> NUM-08", None),  # addition and subtraction before mental math strategies
    ("G4-NUM-02 -> PAT-03", "G4-NUM-02 -> PAT-02", None),  # skip counting before number sequences
    ("GEO-INT-01 -> INT-02", "GEO-INT-01 -> INT-04", None),  # sea level as the zero reference
    ("BIO-SYM-01 -> SYM-02", "BIO-SYM-01 -> SYM-09", None),  # starfish and flowers: rotational symmetry
    ("PHY-LIN-01 -> LIN-05", "PHY-LIN-01 -> LIN-11", None),  # compass bearings and turning angles
]

# Links the graph was missing.
EDGE_ADDITIONS = [
    {
        "source_or_target": "G5-GEO-02 -> PER-01",
        "name": "Length Measurement Prerequisite for Perimeter",
        "description": "Measuring and adding lengths in cm and m is needed before finding the length around a shape.",
        "relation": "prerequisite_of",
    },
]


def edge_id(source_or_target: str) -> str:
    a, b = [x.strip() for x in source_or_target.split("->")]
    return f"{a}__{b}"
