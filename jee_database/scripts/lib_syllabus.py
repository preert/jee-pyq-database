"""JEE Main syllabus keyword map -> chapter/topic auto-suggestion.

Heuristic bootstrap only: the website shows these as editable guesses so you
(and the AI) can refine them. Fields: chapter, topic, tags.
"""
from __future__ import annotations

import re

SYLLABUS: dict[str, list[tuple[str, list[str]]]] = {
    "Physics": [
        ("Units & Measurement", ["dimension", "significant figure", "least count", "error analysis", "vernier", "screw gauge"]),
        ("Kinematics", ["velocity", "acceleration", "displacement", "projectile", "relative velocity", "graph of", "straight line motion"]),
        ("Laws of Motion", ["newton", "friction", "constraint", "pseudo force", "free body", "tension", "incline"]),
        ("Work, Energy & Power", ["work done", "kinetic energy", "potential energy", "power", "collision", "conservation of energy", "work-energy"]),
        ("Rotational Motion", ["torque", "moment of inertia", "angular momentum", "rolling", "angular velocity", "axis of rotation", "centre of mass"]),
        ("Gravitation", ["gravitation", "escape velocity", "orbital", "satellite", "kepler", "gravitational potential", "weight"]),
        ("Properties of Solids & Liquids", ["elastic", "young", "bulk modulus", "surface tension", "viscosity", "bernoulli", "streamline", "fluid", "pressure"]),
        ("Thermodynamics", ["thermodynamic", "entropy", "carnot", "heat engine", "first law", "second law", "isothermal", "adiabatic", "degrees of freedom"]),
        ("Kinetic Theory of Gases", ["ktg", "mean free path", "rms speed", "molecular", "boltzmann"]),
        ("Oscillations & Waves", ["shm", "simple harmonic", "pendulum", "wave", "standing wave", "doppler", "resonance", "frequency", "amplitude", "wave equation"]),
        ("Electrostatics", ["coulomb", "electric field", "gauss", "electric potential", "dipole", "capacit", "dielectric", "charge"]),
        ("Current Electricity", ["current", "resistor", "kirchhoff", "wheatstone", "potentiometer", "meter bridge", "emf", "ohm", "circuit", "galvanometer", "resistivity"]),
        ("Magnetism", ["magnetic", "solenoid", "torque", "dipole moment", "ferromagnetic", "curie", "hysteresis", "earth magnet"]),
        ("EMI & AC", ["inductance", "faraday", "lens law", "self induct", "mutual induct", "impedance", "phasor", "rms", "resonance", "transformer", "ac circuit"]),
        ("Electromagnetic Waves", ["electromagnetic wave", "displacement current", "maxwell", "polarisation", "em wave"]),
        ("Ray Optics", ["refractive index", "prism", "lens", "mirror", "focal length", "magnification", "apparent depth", "total internal", "ray diagram", "optical fiber"]),
        ("Wave Optics", ["interference", "diffraction", "yng", "young", "fringe", "single slit", "polaroid", "wave optics"]),
        ("Dual Nature of Matter", ["photoelectric", "work function", "de broglie", "dual nature", "photon", "stopping potential"]),
        ("Atoms & Nuclei", ["bohr", "hydrogen spectrum", "lyman", "balmer", "radioactive", "half life", "fission", "fusion", "binding energy", "alpha decay", "mass defect"]),
        ("Semiconductors", ["semiconductor", "diode", "transistor", "zener", "logic gate", "junction", "half wave", "full wave", "truth table"]),
        ("Experimental Skills", ["experiment", "meter bridge", "sonometer", "post office box", "potentiometer", "observation"]),
    ],
    "Chemistry": [
        ("Some Basic Concepts", ["mole", "molarity", "molality", "stoichiometry", "limiting reagent", "empirical", "molecular mass", "avogadro"]),
        ("Atomic Structure", ["orbital", "aufbau", "hund", "quantum number", "polyelectronic", "isoelectronic", "spectral", "electronic configuration"]),
        ("Periodic Table", ["periodic", "ionisation", "ionization enthalpy", "electron affinity", "electronegativity", "metallic character", "atomic radius"]),
        ("Chemical Bonding", ["hybridization", "vsepr", "molecular orbital", "bond order", "lone pair", "sigma", "pi bond", "shape of", "formal charge", "mot "]),
        ("States of Matter", ["gas law", "vapour pressure", "liquid", "real gas", "van der waals", "critical", "surface tension", "viscosity"]),
        ("Thermodynamics (Chem)", ["enthalpy", "hess law", "bond enthalpy", "entropy", "gibbs", "heat of reaction", "formation", "thermochemical"]),
        ("Equilibrium", ["equilibrium", "le chatelier", "ka ", "kb ", "ph ", "buffer", "hydrolysis", "solubility product", "degree of dissociation"]),
        ("Redox Reactions", ["redox", "oxidation number", "disproportionation", "balancing"]),
        ("Electrochemistry", ["electrolytic", "galvanic", "nernst", "conductance", "faraday", "electrode", "cell potential", "corrosion", "molar conductivity"]),
        ("Chemical Kinetics", ["rate ", "order of reaction", "half life", "arrhenius", "activation energy", "rate constant", "mechanism"]),
        ("Surface Chemistry", ["adsorption", "catalyst", "colloid", "tyndall", "flocculation", "hemodialysis"]),
        ("s-Block Elements", ["alkali metal", "alkaline earth", "sodium", "potassium", "calcium", "hardness of water", "sodium hydroxide", "sodium carbonate"]),
        ("p-Block Elements", ["halogen", "interhalogen", "oxoacid", "noble gas", "group 13", "group 14", "group 15", "group 16", "group 17", "group 18", "nitric acid", "sulphur", "ammonia"]),
        ("d & f Block Elements", ["transition metal", "lanthanoid", "actinoid", "interstitial", "alloy", "colour of", "standard electrode"]),
        ("Coordination Compounds", ["coordination", "ligand", "crystal field", "werner", "effective atomic", "spin only", "isomerism in", "geometrical isomer"]),
        ("Haloalkanes & Haloarenes", ["haloalkane", "haloarene", "sn1", "sn2", "finkelstein", "swarts", "grignard"]),
        ("Alcohols, Phenols & Ethers", ["alcohol", "phenol", "ether", "williamson", "reimer", "kolbe", "lucas test"]),
        ("Aldehydes, Ketones & Carboxylic Acids", ["aldehyde", "ketone", "carboxylic", "aldol", "cannizzaro", "claisen", "tollens", "faeling", "hvz reaction"]),
        ("Amines", ["amine", "diazonium", "carbylamine", "hoffmann bromamide", "gabriel"]),
        ("Biomolecules", ["amino acid", "protein", "nucleic", "dna", "rna", "vitamin", "glucose", "fructose", "sucrose", "maltose"]),
        ("Polymers", ["polymer", "vulcanisation", "nylon", "bakelite", "rubber", "copolymer"]),
        ("Chemistry in Everyday Life", ["drug", "soap", "detergent", "antacid", "tranquilizer"]),
        ("General Organic Chemistry", ["iupac", "resonance", "aromatic", "electrophilic", "nucleophilic", "inductive", "hyperconjugation", "markovnikov", "isomerism", "stereo", "chirality", "optical activity", "hydrocarbon"]),
        ("Practical Chemistry", ["titration", "indicator", "qualitative", "quantitative", "carius", "estimation", "paper chromatography"]),
    ],
    "Mathematics": [
        ("Sets, Relations & Functions", ["set", "relation", "function", "domain", "range", "codomain", "onto", "one-one", "identity function"]),
        ("Complex Numbers", ["complex number", "modulus", "argument", "de moivre", "cube root of unity", "conjugate"]),
        ("Quadratic Equations", ["quadratic", "discriminant", "roots of", "coefficients of", "nature of roots"]),
        ("Sequences & Series", ["sequence", "series", "arithmetic progression", "geometric progression", "hp ", "sum of terms", "nth term", "ap ", "gp "]),
        ("Binomial Theorem", ["binomial", "coefficient", "middle term", "independent of", "greatest term"]),
        ("Permutations & Combinations", ["permutation", "combination", "arranged", "circular", "distribution", "committee"]),
        ("Probability", ["probability", "conditional", "bayes", "independent event", "die", "urn", "at least", "given that"]),
        ("Matrices & Determinants", ["matrix", "determinant", "adjoint", "inverse of", "rank", "eigen", "singular"]),
        ("Linear Programming", ["linear programming", "constraint", "objective function", "maximize", "minimize", "feasible"]),
        ("Inverse Trigonometric Functions", ["sin-1", "cos-1", "tan-1", "inverse trig", "principal value", "sin−1", "cos−1", "tan−1"]),
        ("Limits, Continuity & Differentiability", ["limit", "continuity", "differentiable", "derivative", "indeterminate", "l hospital", "mean value", "rolle"]),
        ("Application of Derivatives", ["tangent", "normal", "maxima", "minima", "monotonic", "increasing", "decreasing", "approximation", "rate of change"]),
        ("Indefinite & Definite Integration", ["integral", "integrate", "antiderivative", "substitution", "by parts", "definite", "properties of definite"]),
        ("Area Under Curves", ["area enclosed", "area bounded", "region bounded"]),
        ("Differential Equations", ["differential equation", "dy/dx", "order of", "degree of", "solution of", "homogeneous", "linear differential"]),
        ("Coordinate Geometry - Straight Line", ["straight line", "distance between", "slope", "family of lines", "angle between", "foot of perpendicular", "reflection"]),
        ("Circles", ["circle", "tangent to", "director circle", "radical", "chord of contact"]),
        ("Conic Sections", ["parabola", "ellipse", "hyperbola", "conic", "focus", "directrix", "latus rectum", "eccentricity", "normal to"]),
        ("Vectors", ["vector", "cross product", "dot product", "scalar triple", "coplanar", "collinear", "unit vector", "position vector"]),
        ("3D Geometry", ["direction cosine", "direction ratio", "skew lines", "shortest distance", "plane", "line in 3d", "projection vector"]),
        ("Statistics", ["mean", "median", "mode", "variance", "standard deviation", "correlation", "deviation"]),
        ("Mathematical Reasoning", ["logical", "statement", "implication", "tautology", "contradiction", "quantifier", "conjunction"]),
        ("Number Systems", ["gcd", "euclid", "divisibility", "remainder", "greatest integer", "fractional part", "unit digit"]),
    ],
}

_CHAPTER_RES: list[tuple[str, str, re.Pattern]] = [
    (subj, chap, re.compile("|".join(re.escape(k) for k in kws), re.I))
    for subj, chapters in SYLLABUS.items()
    for chap, kws in chapters
]


def guess_chapter(subject: str, text: str) -> tuple[str | None, list[str]]:
    """Return (best_chapter, matched_keywords) for a question."""
    if not text:
        return None, []
    scores: dict[str, tuple[int, list[str]]] = {}
    for subj, chap, rx in _CHAPTER_RES:
        if subj != subject:
            continue
        hits = [m.group(0).lower() for m in rx.finditer(text)]
        if hits:
            prev = scores.get(chap, (0, []))
            scores[chap] = (prev[0] + len(hits), prev[1] + hits)
    if not scores:
        return None, []
    chap, (n, hits) = max(scores.items(), key=lambda kv: kv[1][0])
    return chap, sorted(set(hits))[:6]
