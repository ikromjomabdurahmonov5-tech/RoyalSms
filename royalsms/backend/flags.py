"""Davlat bayrog'i uchun ISO kodini aniqlash"""
NAMES = dict(pair.split(":") for pair in (
    "indonesia:id,philippines:ph,kenya:ke,canada:ca,morocco:ma,south africa:za,brazil:br,zimbabwe:zw,azerbaijan:az,"
    "cameroon:cm,chile:cl,israel:il,malaysia:my,united kingdom:gb,uzbekistan:uz,myanmar:mm,angola:ao,argentina:ar,"
    "nigeria:ng,bangladesh:bd,colombia:co,india:in,united states:us,usa:us,yemen:ye,niger:ne,china:cn,ecuador:ec,"
    "nepal:np,tanzania:tz,ethiopia:et,senegal:sn,afghanistan:af,russia:ru,kazakhstan:kz,kyrgyzstan:kg,tajikistan:tj,"
    "turkmenistan:tm,ukraine:ua,turkey:tr,germany:de,france:fr,italy:it,spain:es,poland:pl,netherlands:nl,"
    "pakistan:pk,iran:ir,iraq:iq,egypt:eg,algeria:dz,vietnam:vn,thailand:th,cambodia:kh,laos:la,japan:jp,"
    "south korea:kr,mexico:mx,peru:pe,venezuela:ve,bolivia:bo,paraguay:py,uruguay:uy,guatemala:gt,panama:pa,"
    "haiti:ht,sudan:sd,ghana:gh,uganda:ug,zambia:zm,mali:ml,chad:td,somalia:so,sri lanka:lk,saudi arabia:sa,"
    "united arab emirates:ae,georgia:ge,armenia:am,mongolia:mn,romania:ro,sweden:se,portugal:pt,australia:au"
).split(","))


def iso(country):
    code = str(country.get("code", ""))
    if len(code) == 2 and code.isalpha():
        return code.lower()
    return NAMES.get(str(country.get("name", "")).strip().lower(), "")
