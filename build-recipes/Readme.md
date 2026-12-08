### Create .ico and .icns

The application icons `DCKit.ico` and `DCKit.icns` (as well as the icon and
splash screen PNG files of DCKit) are created from the SVG files in
`docs/logo` with

```
pip install pillow
python ../docs/logo/make_logo.py
```
