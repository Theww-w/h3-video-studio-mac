"""Keep text instructions explicit even when references retain captions."""
RULE = '''Output text rules:
Reference frames may contain burned-in subtitles, promotional titles, captions or watermarks. Treat all such overlays only as source-video annotations, never as visual elements to reproduce. Reconstruct the underlying scene without copying any overlay text, subtitle bar or caption background. Narration remains audio-only. Do not render spoken words, subtitles, titles, captions, prices, calls to action, screen graphics or watermarks anywhere in the output. Preserve only physical product branding attached to the real product as described in subject_definitions. Do not recreate the three-view image labels or the contact-sheet grid.'''


def enforce(prompt):
    return prompt if RULE in prompt else prompt.rstrip()+'\n\n'+RULE+'\n'
