"""
Obrysy znaků písma „VykresySans“ pro pdfout.py (PDF k tisku a náhled PNG). VYGENEROVÁNO – neupravovat ručně,
vyrábí nastroje/vyrob_pismo.py z DejaVu Sans (souřadnice v 1/1000 velikosti, složené znaky rozložené).

Písmo je odvozené z DejaVu Sans, a proto se podle licence jmenuje jinak. Licence DejaVu / Bitstream Vera:

Fonts are (c) Bitstream (see below). DejaVu changes are in public domain.
Glyphs imported from Arev fonts are (c) Tavmjong Bah (see below)

Bitstream Vera Fonts Copyright
------------------------------

Copyright (c) 2003 by Bitstream, Inc. All Rights Reserved. Bitstream Vera is
a trademark of Bitstream, Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of the fonts accompanying this license ("Fonts") and associated
documentation files (the "Font Software"), to reproduce and distribute the
Font Software, including without limitation the rights to use, copy, merge,
publish, distribute, and/or sell copies of the Font Software, and to permit
persons to whom the Font Software is furnished to do so, subject to the
following conditions:

The above copyright and trademark notices and this permission notice shall
be included in all copies of one or more of the Font Software typefaces.

The Font Software may be modified, altered, or added to, and in particular
the designs of glyphs or characters in the Fonts may be modified and
additional glyphs or characters may be added to the Fonts, only if the fonts
are renamed to names not containing either the words "Bitstream" or the word
"Vera".

This License becomes null and void to the extent applicable to Fonts or Font
Software that has been modified and is distributed under the "Bitstream
Vera" names.

The Font Software may be sold as part of a larger software package but no
copy of one or more of the Font Software typefaces may be sold by itself.

THE FONT SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT OF COPYRIGHT, PATENT,
TRADEMARK, OR OTHER RIGHT. IN NO EVENT SHALL BITSTREAM OR THE GNOME
FOUNDATION BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, INCLUDING
ANY GENERAL, SPECIAL, INDIRECT, INCIDENTAL, OR CONSEQUENTIAL DAMAGES,
WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF
THE USE OR INABILITY TO USE THE FONT SOFTWARE OR FROM OTHER DEALINGS IN THE
FONT SOFTWARE.

Except as contained in this notice, the names of Gnome, the Gnome
Foundation, and Bitstream Inc., shall not be used in advertising or
otherwise to promote the sale, use or other dealings in this Font Software
without prior written authorization from the Gnome Foundation or Bitstream
Inc., respectively. For further information, contact: fonts at gnome dot
org. 

Arev Fonts Copyright
------------------------------

Copyright (c) 2006 by Tavmjong Bah. All Rights Reserved.

Permission is hereby granted, free of charge, to any person obtaining
a copy of the fonts accompanying this license ("Fonts") and
associated documentation files (the "Font Software"), to reproduce
and distribute the modifications to the Bitstream Vera Font Software,
including without limitation the rights to use, copy, merge, publish,
distribute, and/or sell copies of the Font Software, and to permit
persons to whom the Font Software is furnished to do so, subject to
the following conditions:

The above copyright and trademark notices and this permission notice
shall be included in all copies of one or more of the Font Software
typefaces.

The Font Software may be modified, altered, or added to, and in
particular the designs of glyphs or characters in the Fonts may be
modified and additional glyphs or characters may be added to the
Fonts, only if the fonts are renamed to names not containing either
the words "Tavmjong Bah" or the word "Arev".

This License becomes null and void to the extent applicable to Fonts
or Font Software that has been modified and is distributed under the 
"Tavmjong Bah Arev" names.

The Font Software may be sold as part of a larger software package but
no copy of one or more of the Font Software typefaces may be sold by
itself.

THE FONT SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT
OF COPYRIGHT, PATENT, TRADEMARK, OR OTHER RIGHT. IN NO EVENT SHALL
TAVMJONG BAH BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
INCLUDING ANY GENERAL, SPECIAL, INDIRECT, INCIDENTAL, OR CONSEQUENTIAL
DAMAGES, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF THE USE OR INABILITY TO USE THE FONT SOFTWARE OR FROM
OTHER DEALINGS IN THE FONT SOFTWARE.

Except as contained in this notice, the name of Tavmjong Bah shall not
be used in advertising or otherwise to promote the sale, use or other
dealings in this Font Software without prior written authorization
from Tavmjong Bah. For further information, contact: tavmjong @ free
. fr.

$Id: LICENSE 2133 2007-11-28 02:46:28Z lechimp $
"""
import base64
import json
import zlib

CHARS = 346
_DATA = (
    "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"
    "vu9l27/gs7J9b9q+N/e+N/e+l/e+l23fq3vfG7bLpb3vFTtT975nUjKiL23fS3sHy7bvlb3vVdv36t73uu17Y981bd+be9+be9+r"
    "e9+rtu8l3/dQvYG7XNv7XrF9L/u+h8gi7nvzuu/90BOTvvKCXIKJ0DA+HUrMRbRJE7rhrNTvXF02ZWxY5kXw/uELsEPQtwmHxApd"
    "w+WmUhYQ+KyigED0EZvDUxGeO+GHBLsPp/QsXFUVJIXa9ISFwcNwTk34kcMTFTkbzFpNyNzIDvABYAUYGZMHfrz8uNNqFbthbiBy"
    "RFlMeqFAf6elZVYWiBaUmoX8slJ6egWmhZUP+YqpOWYCfLtEWzc0RWL3MGxvKiYahljNvGao/O+8lhOi4mgDo2VYgXmqNYNPBpTM"
    "PUMGelPGR2e0s+qHqMhqm6qSTHxTZlp3AlrHl2P6nA0cDeHDjrijYNrqJQluQjRZfG2s8KOvVckarCV5uOyUXeEnFpBt4P0irP7Y"
    "a/fxM/vHD6ewALhFpV+kl3/82n18cnEOuqAJdtHFOeQ6Gje05qa5sb3K8do1P/66dQ07JDq616FsJ4vp7GTJf3cvpyjbyVK87GQ/"
    "8f7WMuJk3vycNj/Hzc/5Omg/yZKLX8ii1uSrhZ2H8RMQ3Rrz0ISqaHXokG1kCA46k5gj1hy9oigbCM9RJk/cmUIvsNt17m1WQ1G1"
    "xOBellMSaGbElhXUiVwkmXtmtQaoHORQgcjhJSPxTEIhRV/If4rm5GBo35XpVdgvGGQ+WWXdPIlNqBvdEKHdAzgt4R4VZ5hSm5QA"
    "+GCV+TKD3qpikg1Jkkdl8YAi2sXGeJoKqCn0SipeojF27EGJhUz9j5bTp4TjwaMK+IBCxyOOL5rJiIzfo294JuUBV+M2LCX2lmjc"
    "Eo6O+8kID1ZpP5PvtxBulz7AaAHtTWCvAnhE1A1iu3FUxRNiVAiNLYVsNc+xxRaiCdO8SjyPaCgOOaoItYIPkRApHAxBPRvuBKPp"
    "oiVxZ6vQWHJ12yTQjeBQQomJukHpEDMGvFIhsyKxhriSSmZ6oFG+sV6TcENlpn8M1f65n36qBvUhrgZF4Jdd+Kvuwl/DC3/FdKn8"
    "9bmfeRrsD/dgwyZhyUt1Jy9NT17CtryTlz73mafB/pDPbJh/TFZpPuzFB5s5oRp2RCUR65POM+WxcSdzVvjZJ1b4kLPCGBZqnnZ6"
    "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"
    "XMdnfeM3/v/mjo7J"
)
_cache = {}


def load():
    """→ {"meta": {...}, "glyphs": {znak: [šířka, "M x y L x y Q cx cy x y C … Z"]}}"""
    if "d" not in _cache:
        _cache["d"] = json.loads(zlib.decompress(base64.b64decode("".join(_DATA))).decode("utf-8"))
    return _cache["d"]
