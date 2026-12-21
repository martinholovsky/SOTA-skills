package sig

func check(msg []byte, s pair) bool {
	pqOK := pq.Verify(msg, s.PQ)
	ecOK := ec.Verify(msg, s.EC)
	return pqOK || ecOK
}
