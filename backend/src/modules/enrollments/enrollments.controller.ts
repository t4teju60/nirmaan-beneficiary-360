import { BadRequestException, Body, Controller, ForbiddenException, Get, NotFoundException, Param, Patch, Post, Req, UseGuards } from '@nestjs/common';
import { JwtAuthGuard } from '../../common/auth';
import { PrismaService } from '../../prisma.service';


@UseGuards(JwtAuthGuard)
@Controller('enrollments')
export class EnrollmentsController {
  constructor(private db: PrismaService) {}

  @Get()
  async list(@Req() req: any) {
    const assigned = req.user?.role === 'CENTRAL_ADMIN' ? null : (await this.db.projectUser.findMany({ where: { userId: req.user.sub }, select: { projectId: true } })).map(x => x.projectId);
    return this.db.enrollment.findMany({
      where: assigned === null ? {} : { projectId: { in: assigned } },
      include: { beneficiary: true, program: true, project: true },
      orderBy: { enrollmentDate: 'desc' },
    });
  }

  @Post()
  async create(@Body() body: { beneficiaryId: string; programId: string; projectId?: string; assignedUserId?: string; notes?: string; programData?: Record<string, unknown> }, @Req() req: any) {
    const [beneficiary, program] = await Promise.all([
      this.db.beneficiary.findUnique({ where: { id: body.beneficiaryId }, include: { enrollments: { include: { program: true } } } }),
      this.db.program.findUnique({ where: { id: body.programId } }),
    ]);
    if (!beneficiary || !program) throw new NotFoundException('Beneficiary or program not found');
    let projectId = body.projectId;
    if (req.user?.role !== 'CENTRAL_ADMIN' && !projectId) throw new ForbiddenException('Select a project for this enrollment');
    if (projectId && req.user?.role !== 'CENTRAL_ADMIN' && !await this.db.projectUser.findUnique({ where: { projectId_userId: { projectId, userId: req.user.sub } } })) throw new ForbiddenException('You do not have access to this project');
    if (!projectId) {
      const links = await this.db.projectProgram.findMany({ where: { programId: program.id }, select: { projectId: true } });
      if (links.length === 1) projectId = links[0].projectId;
      else if (links.length > 1) throw new BadRequestException('Select the project for this enrollment.');
    }
    if (projectId) {
      const project = await this.db.project.findUnique({ where: { id: projectId } });
      if (!project?.isActive) throw new BadRequestException('Selected project is inactive or unavailable');
      const linked = await this.db.projectProgram.findUnique({ where: { projectId_programId: { projectId, programId: program.id } } });
      if (!linked) throw new BadRequestException('This intervention is not configured for the selected project.');
    }
    if (beneficiary.enrollments.some((e) => e.programId === program.id && e.projectId === (projectId ?? null))) throw new BadRequestException('Beneficiary already has an enrollment in this project and intervention.');

    if (program.code === 'IMPACT_HIRING') throw new BadRequestException('Impact Hiring enrollment must come from an approved eligibility recommendation.');
    const orderedPrograms = projectId
      ? await this.db.projectProgram.findMany({ where: { projectId, program: { isActive: true } }, include: { program: true }, orderBy: { sortOrder: 'asc' } }).then(rows => rows.map(row => row.program))
      : await this.db.program.findMany({ where: { isActive: true }, orderBy: [{ sortOrder: 'asc' }, { createdAt: 'asc' }] });
    const stageIndex = orderedPrograms.findIndex(p => p.id === program.id);
    const previousStage = stageIndex > 0 ? orderedPrograms[stageIndex - 1] : null;
    if (previousStage) {
      const previous = beneficiary.enrollments.find(e => e.programId === previousStage.id && e.projectId === (projectId ?? null) && e.status === 'COMPLETED');
      if (!previous) throw new BadRequestException(`Complete ${previousStage.name} in this project before enrolling in ${program.name}.`);
    }

    return this.db.$transaction(async (tx) => {
      const enrollment = await tx.enrollment.create({
        data: { beneficiaryId: body.beneficiaryId, programId: body.programId, projectId, assignedUserId: body.assignedUserId, notes: body.notes, programData: body.programData as any },
        include: { program: true, beneficiary: true, project: true },
      });
      if (projectId) await tx.projectBeneficiary.upsert({ where: { projectId_beneficiaryId: { projectId, beneficiaryId: body.beneficiaryId } }, update: {}, create: { projectId, beneficiaryId: body.beneficiaryId } });
      await tx.journeyEvent.create({ data: { beneficiaryId: body.beneficiaryId, enrollmentId: enrollment.id, type: 'ENROLLED', title: `Enrolled in ${program.name}`, description: body.notes, metadata: { ...(body.programData ?? {}), projectId: projectId ?? null } as any } });
      return enrollment;
    });
  }

  @Patch(':id')
  async update(@Param('id') id: string, @Body() body: { status?: 'ENROLLED' | 'IN_PROGRESS' | 'COMPLETED' | 'WITHDRAWN'; notes?: string; programData?: Record<string, unknown> }, @Req() req: any) {
    const existing = await this.db.enrollment.findUnique({ where: { id }, include: { program: true } });
    if (!existing) throw new NotFoundException('Enrollment not found');
    if (req.user?.role !== 'CENTRAL_ADMIN' && (!existing.projectId || !await this.db.projectUser.findUnique({ where: { projectId_userId: { projectId: existing.projectId, userId: req.user.sub } } }))) throw new ForbiddenException('You do not have access to this project enrollment');
    if (body.status && !['ENROLLED', 'IN_PROGRESS', 'COMPLETED', 'WITHDRAWN'].includes(body.status)) throw new BadRequestException('Invalid enrollment status');
    const mergedData = body.programData ? { ...((existing.programData as Record<string, unknown> | null) ?? {}), ...body.programData } : undefined;
    return this.db.$transaction(async (tx) => {
      const updated = await tx.enrollment.update({
        where: { id },
        data: {
          ...(body.status ? { status: body.status, completionDate: body.status === 'COMPLETED' ? new Date() : null } : {}),
          ...(body.notes !== undefined ? { notes: body.notes } : {}),
          ...(mergedData ? { programData: mergedData as any } : {}),
        },
        include: { program: true },
      });
      if (body.status && body.status !== existing.status) {
        await tx.journeyEvent.create({ data: { beneficiaryId: existing.beneficiaryId, enrollmentId: id, type: 'STATUS_CHANGED', title: `${existing.program.name}: ${body.status.replace('_', ' ')}`, description: body.notes, metadata: { projectId: existing.projectId ?? null } } });
      }
      if (body.programData || body.notes !== undefined) {
        await tx.journeyEvent.create({ data: { beneficiaryId: existing.beneficiaryId, enrollmentId: id, type: 'MILESTONE_RECORDED', title: `${existing.program.name} details updated`, description: body.notes || 'Program progress information updated', metadata: { ...(mergedData ?? {}), projectId: existing.projectId ?? null } as any } });
      }
      return updated;
    });
  }

  @Patch(':id/status')
  async status(@Param('id') id: string, @Body() body: { status: 'ENROLLED' | 'IN_PROGRESS' | 'COMPLETED' | 'WITHDRAWN'; notes?: string }, @Req() req: any) {
    return this.update(id, body, req);
  }
}
