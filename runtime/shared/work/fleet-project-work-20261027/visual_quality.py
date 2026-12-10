"""Basic publication integrity checks, not a scientific or aesthetic grade."""
import io,re
from PIL import Image

def image_check(path,min_width=1920,min_height=1080):
 try:
  with Image.open(path) as image:
   if image.width>8192 or image.height>8192:raise ValueError('Preview exceeds bounded image size')
   if image.width<min_width or image.height<min_height:raise ValueError('Preview must be a real 1920×1080 capture, not a placeholder')
   image.verify()
  with Image.open(path) as image:
   image.load();sample=image.convert('RGB');sample.thumbnail((128,72));colors=sample.getcolors(9217)
   if colors is not None and (len(colors)<24 or max(n for n,c in colors)/float(sample.width*sample.height)>.985):raise ValueError('Preview is blank or nearly uniform; capture the actual interactive output')
   return {'width':image.width,'height':image.height,'decoded':True,'visual_review':'required'}
 except (OSError,SyntaxError,TypeError) as e:raise ValueError('Preview cannot be decoded as an image') from e

def page_check(path):
 text=path.read_text(errors='replace')
 plain=re.sub(r'<script\b.*?</script>|<style\b.*?</style>','',text,flags=re.S|re.I)
 controls=len(re.findall(r'<(?:button|input|select)\b',plain,re.I))+len(re.findall(r'createElement\(["\'](?:button|input|select)["\']',text))
 if len(text)<1600 or controls<2:raise ValueError('Interactive lab is unfinished: a title, links or static table is not the required workspace')
 return {'interactive_elements':controls,'visual_review':'required','scientific_validation':'not implied'}
