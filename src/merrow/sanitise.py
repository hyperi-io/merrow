"""The one SVG allowlist: what a pack build keeps of an icon, and what render lets into its page.

Only allowlisted SVG shape, paint, gradient, clip, mask, filter and text elements
and attributes survive, so a body is safe to paste into a page.
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping

SVG = "http://www.w3.org/2000/svg"
XLINK = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG)
ET.register_namespace("xlink", XLINK)
# Render pastes group icons into the page without Mermaid's sanitiser, so only these
# elements and attributes survive. Anything else is dropped with its subtree.
ELEMENTS = frozenset(
    "svg g defs symbol use switch path rect circle ellipse line polyline polygon "
    "text tspan textPath image linearGradient radialGradient stop pattern clipPath "
    "mask marker filter feBlend feColorMatrix feComponentTransfer feComposite "
    "feConvolveMatrix feDiffuseLighting feDisplacementMap feDistantLight "
    "feDropShadow feFlood feFuncA feFuncB feFuncG feFuncR feGaussianBlur feMerge "
    "feMergeNode feMorphology feOffset fePointLight feSpecularLighting "
    "feSpotLight feTile feTurbulence".split()
)
ATTRIBUTES = frozenset(
    "id style transform d x y x1 x2 y1 y2 cx cy r rx ry fx fy fr width height points "
    "viewBox preserveAspectRatio offset gradientUnits gradientTransform spreadMethod "
    "patternUnits patternContentUnits patternTransform clipPathUnits maskUnits "
    "maskContentUnits filterUnits primitiveUnits markerUnits markerWidth "
    "markerHeight refX refY orient dx dy rotate textLength lengthAdjust startOffset "
    "fill fill-opacity fill-rule stroke stroke-width stroke-opacity stroke-linecap "
    "stroke-linejoin stroke-miterlimit stroke-dasharray stroke-dashoffset opacity "
    "color clip-path clip-rule mask filter marker-start marker-mid marker-end display "
    "visibility overflow stop-color stop-opacity flood-color flood-opacity "
    "lighting-color font-family font-size font-style font-weight font-variant "
    "font-stretch text-anchor text-decoration letter-spacing word-spacing "
    "dominant-baseline alignment-baseline baseline-shift writing-mode direction "
    "mix-blend-mode isolation shape-rendering text-rendering image-rendering "
    "color-interpolation color-interpolation-filters vector-effect paint-order "
    "in in2 result mode operator type values k1 k2 k3 k4 stdDeviation tableValues "
    "slope intercept amplitude exponent order kernelMatrix divisor bias targetX "
    "targetY edgeMode scale xChannelSelector yChannelSelector baseFrequency "
    "numOctaves seed stitchTiles radius surfaceScale diffuseConstant "
    "specularConstant specularExponent azimuth elevation z pointsAtX pointsAtY "
    "pointsAtZ limitingConeAngle href font line-height text-align text-indent "
    "text-transform text-decoration-line text-decoration-style "
    "text-decoration-color marker pointer-events white-space enable-background".split()
)
# Elements that run script, retarget an attribute to one or load a resource, which `clean` reports.
ACTIVE_TAGS = frozenset(
    "script foreignObject set animate animateMotion animateTransform "
    "img iframe embed object audio video".split()
)
# A link may point at an id in the icon, or inline a raster the browser can show.
_SAFE_HREF = re.compile(r"#|data:image/(png|jpeg|gif|webp|bmp);base64,")
_URL = re.compile(r"url\(\s*['\"]?\s*([^)'\"\s]*)", re.IGNORECASE)
_DANGEROUS = re.compile(r"javascript:|expression\(|@import|\\", re.IGNORECASE)


def local_name(tag: object) -> tuple[str, str]:
    """Return an element tag's namespace and local name."""
    if not isinstance(tag, str):
        return "", ""
    if tag.startswith("{"):
        namespace, _, local = tag[1:].partition("}")
        return namespace, local
    return "", tag


def _safe_value(value: str) -> bool:
    """Return whether a value refers to nothing off the icon and holds no script."""
    return not _DANGEROUS.search(value) and all(
        ref.startswith("#") for ref in _URL.findall(value)
    )


def _style_attribute(value: str) -> tuple[str, bool]:
    """Return a `style` value cut to its allowlisted, safe declarations, and whether it held an unsafe one."""
    kept, unsafe = [], False
    for declaration in value.split(";"):
        prop, _, text = declaration.partition(":")
        prop = prop.strip().lower()
        if prop.startswith("on") or not _safe_value(text):
            unsafe = True
        elif prop in ATTRIBUTES - {"style", "id", "href"}:
            kept.append(f"{prop}:{text.strip()}")
    return ";".join(kept), unsafe


def sanitise(root: ET.Element, css: Mapping[str, Mapping[str, str]]) -> bool:
    """Cut `root` to allowlisted elements and attributes, inlining `css` class rules.

    Returns whether anything that runs script or reaches off the icon was dropped.
    """
    unsafe = False
    for parent in list(root.iter()):
        for child in list(parent):
            namespace, local = local_name(child.tag)
            if local == "a":
                child.tag, local = f"{{{SVG}}}g" if namespace else "g", "g"
            if namespace not in ("", SVG) or local not in ELEMENTS:
                unsafe = unsafe or local in ACTIVE_TAGS
                parent.remove(child)
    for element in root.iter():
        # Inlined first, so a CSS declaration passes the same checks as an attribute.
        for name in (element.attrib.pop("class", None) or "").split():
            for prop, value in css.get(name, {}).items():
                element.set(prop, value)
        image = local_name(element.tag)[1] == "image"
        for attribute, value in list(element.attrib.items()):
            namespace, local = local_name(attribute)
            keep = local in ATTRIBUTES and namespace in ("", XLINK)
            keep = keep and (local == "href" or not namespace)
            if local == "style" and keep:
                value, bad = _style_attribute(value)
                element.set(attribute, value)
                keep = keep and bool(value)
            elif local == "href":
                link = value.strip()
                bad = not (_SAFE_HREF.match(link) and (image or link.startswith("#")))
                keep = keep and not bad
            else:
                bad = local.lower().startswith(("on", "src")) or not _safe_value(value)
                keep = keep and not bad
            unsafe = unsafe or bad
            if not keep:
                del element.attrib[attribute]
    return unsafe


def safe_body(body: str) -> str:
    """Return an icon body cut to the allowlisted elements and attributes `clean` keeps.

    Render runs it on every group icon, so a pack an older merrow built, or one
    written by hand, puts nothing in the page that runs or reaches off the icon.

    Raises:
        xml.etree.ElementTree.ParseError: The body isn't well-formed SVG.
    """
    root = ET.fromstring(  # noqa: S314 -- expat refuses entity expansion attacks
        f'<svg xmlns="{SVG}" xmlns:xlink="{XLINK}">{body}</svg>'
    )
    sanitise(root, {})
    return "".join(ET.tostring(child, encoding="unicode") for child in root)
