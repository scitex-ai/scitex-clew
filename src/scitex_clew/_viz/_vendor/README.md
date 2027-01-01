# Verification page assets

- Mermaid 13.0.0. [Original JavaScript](https://cdn.jsdelivr.net/npm/mermaid@13.0.0/dist/mermaid.min.js), [MIT license](https://cdn.jsdelivr.net/npm/mermaid@13.0.0/LICENSE). The original bundle also contains its third-party notices. The versioned file matched the previous unversioned URL byte for byte at the time of vendoring.
- Font Awesome Free 6.5.1. [Original CSS](https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css), [original font directory](https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/webfonts/), [upstream license text](https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.5.1/LICENSE.txt). The CSS uses MIT and the font files use SIL OFL 1.1.

The packaged assets are exact copies. HTML export embeds the script and fonts
as data URLs and replaces the relative font URLs in the embedded CSS. The
export includes the license texts. Run `sha256sum -c SHA256SUMS` in this
directory to check the asset bytes.
