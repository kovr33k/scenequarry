"""Generic conditions per source for `permit --preset`.

A preset **is not a license**: it records what the source usually says and obliges whoever
signs to check the item's page, because only that page says the real condition of that
video. That is why every text ends in "check the source's page: <url>" and
`fetch` keeps requiring the separate human approval.
"""

PERMIT_PRESETS = {
    "youtube": {
        "url": "https://www.youtube.com/t/terms",
        "text": (
            "General YouTube conditions: each video may be under the standard license "
            "(all rights reserved) or Creative Commons CC BY; the real license "
            "appears on the video's own page — check the source's page: "
            "https://www.youtube.com/t/terms"
        ),
    },
    "nasa": {
        "url": "https://www.nasa.gov/nasa-brand-center/images-and-media/",
        "text": (
            "General NASA conditions: the material is usually in the public domain for "
            "non-commercial use, but there are exceptions (logos, brands, images of people "
            "and third-party material) — check the source's page: "
            "https://www.nasa.gov/nasa-brand-center/images-and-media/"
        ),
    },
    "commons": {
        "url": "https://commons.wikimedia.org/wiki/Commons:Licensing",
        "text": (
            "General Wikimedia Commons conditions: each file has its own "
            "free license (CC BY, CC BY-SA, public domain) with a credit requirement "
            "and, sometimes, share-alike — check the source's page: "
            "https://commons.wikimedia.org/wiki/Commons:Licensing"
        ),
    },
    "pexels": {
        "url": "https://www.pexels.com/license/",
        "text": (
            "General Pexels conditions: free use, including commercial, no credit "
            "required, but reselling the file as is or using identifiable people and "
            "brands in an offensive way is forbidden — check the source's page: "
            "https://www.pexels.com/license/"
        ),
    },
    "pixabay": {
        "url": "https://pixabay.com/service/license-summary/",
        "text": (
            "General Pixabay conditions: free use, including commercial, no credit "
            "required, but redistributing the file as is or using identifiable people and "
            "brands in an offensive way is forbidden — check the source's page: "
            "https://pixabay.com/service/license-summary/"
        ),
    },
}
