"""Channel-specific duration settings; legacy values remain a fallback."""
def duration_value(config,provider=None):
    provider=provider or config.get('视频生成渠道','RunningHub')
    return config.get('H3指定秒数',config.get('创作指定秒数')) if provider=='RunningHub' else config.get('豆包指定秒数',14)

def defaults(config):
    return {'H3指定秒数':config.get('H3指定秒数',config.get('创作指定秒数',25)),
            'H3随机时长':config.get('H3随机时长',config.get('随机20到30秒',False)),
            '豆包指定秒数':config.get('豆包指定秒数',14)}
