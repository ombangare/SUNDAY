import re, uuid
from pathlib import Path
from .storage import totals

class Documents:
    def __init__(self,root): self.root=Path(root).resolve(); self.root.mkdir(parents=True,exist_ok=True)
    def output(self,title,ext):
        slug=re.sub(r'[^\w -]','',title,flags=re.UNICODE).strip()[:65] or 'document'; return self.root/f'{slug}-{uuid.uuid4().hex[:8]}.{ext}'
    def word(self,title,sections):
        from docx import Document
        d=Document(); d.add_heading(title,0)
        for s in sections: d.add_heading(s['title'],1); d.add_paragraph('\n'.join(s['points']))
        p=self.output(title,'docx'); d.save(p); Document(p); return p
    def ppt(self,title,sections,style):
        from pptx import Presentation
        from pptx.util import Inches,Pt
        from pptx.dml.color import RGBColor
        r=Presentation(); r.slide_width=Inches(13.333); r.slide_height=Inches(7.5)
        palettes={'minimalist':('FFFFFF','202A35','287B6C'),'professional':('F2F5FA','192D50','285AA8'),'creative':('202335','FFFFFF','FFBC69')}
        bg,fg,accent=map(RGBColor.from_string,palettes[style]);
        for i,s in enumerate([{'title':title,'points':[]}]+sections):
            slide=r.slides.add_slide(r.slide_layouts[6]); fill=slide.background.fill; fill.solid(); fill.fore_color.rgb=bg
            box=slide.shapes.add_textbox(Inches(.85), Inches(.7 if i else 2.5), Inches(11.6), Inches(1.45)); tf=box.text_frame; tf.word_wrap=True; p=tf.paragraphs[0]; p.text=s['title']; p.font.size=Pt(34 if i else 46); p.font.bold=True; p.font.color.rgb=fg
            if i:
                tf=slide.shapes.add_textbox(Inches(1), Inches(2.1), Inches(11.1), Inches(4.7)).text_frame; tf.word_wrap=True
                for j,point in enumerate(s['points']):
                    p=tf.paragraphs[0] if not j else tf.add_paragraph(); p.text='• '+point; p.font.size=Pt(23); p.font.color.rgb=fg; p.space_after=Pt(14)
            tf=slide.shapes.add_textbox(Inches(.85), Inches(6.95), Inches(11.5), Inches(.3)).text_frame; p=tf.paragraphs[0]; p.text=f'SUNDAY  /  {i+1:02}'; p.font.size=Pt(12); p.font.color.rgb=accent
        path=self.output(title,'pptx'); r.save(path); assert len(Presentation(path).slides)==len(sections)+1; return path
    def pdf(self,title,sections):
        from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer
        from reportlab.lib.styles import getSampleStyleSheet
        from xml.sax.saxutils import escape
        # ReportLab built-in fonts handle English/Latin; do not silently drop Unicode text.
        if any(ord(ch)>255 for ch in title+"".join(s["title"]+"".join(s["points"]) for s in sections)): raise ValueError("PDF currently supports Latin text only; use Word for Hindi.")
        p=self.output(title,"pdf"); styles=getSampleStyleSheet(); flow=[Paragraph(escape(title),styles["Title"])]
        for s in sections:
            flow.append(Paragraph(escape(s["title"]),styles["Heading2"])); flow.extend(Paragraph(escape(point),styles["BodyText"]) for point in s["points"]); flow.append(Spacer(1,12))
        SimpleDocTemplate(str(p)).build(flow)
        from pypdf import PdfReader
        with p.open("rb") as f: assert len(PdfReader(f).pages)>0
        return p
    def spreadsheet(self,title,rows):
        from openpyxl import Workbook,load_workbook
        from openpyxl.styles import Font,PatternFill
        w=Workbook(); s=w.active; s.title='Invoices'; s.append(['Invoice','Customer','Description','Quantity','Unit price INR','Tax %','Subtotal INR','Tax INR','Total INR'])
        for r in rows:
            a,b,c=totals(r); values=[r['id'],r['name'],r['description'],r['quantity'],r['unit_cents']/100,r['tax_bp']/100,a/100,b/100,c/100]; s.append(values)
            for cell in s[s.max_row][:3]: cell.data_type='s'
        s.append(['TOTAL',None,None,None,None,None,*[sum(totals(r)[i] for r in rows)/100 for i in range(3)]])
        for c in s[1]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='245B61')
        for col,width in zip('ABCDEFGHI',[19,28,38,12,17,12,18,16,18]): s.column_dimensions[col].width=width
        for row in s.iter_rows(min_row=2,min_col=5,max_col=9):
            for cell in row: cell.number_format='#,##0.00'
        s.freeze_panes='A2'; p=self.output(title,'xlsx'); w.save(p); w.close(); check=load_workbook(p,read_only=True); check.close(); return p
