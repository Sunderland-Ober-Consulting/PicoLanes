import sys, socket
sys.path.insert(0, r"<checkout>\python")
from lanebase import ports
P = 47391
for desc, fam, addr, v6only in (("[::1] v6only", socket.AF_INET6, "::1", 1), ("[::] dual", socket.AF_INET6, "::", 0), ("[::] v6only", socket.AF_INET6, "::", 1)):
    s = socket.socket(fam, socket.SOCK_STREAM)
    s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, v6only)
    s.bind((addr, P)); s.listen(1)
    print(desc, "listening; ports.free ->", ports.free(P))
    s.close()
